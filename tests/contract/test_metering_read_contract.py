"""Contract tests for the MeteringRead port."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import pytest

from finsight.adapters.metering.billing_export_bill_source import BillingExportBillSource
from finsight.adapters.metering.dynamo_metering_read import DynamoMeteringRead
from finsight.core.config.price_table import load_price_table

if TYPE_CHECKING:
    from finsight.domain.ports import MeteringRead

pytestmark = pytest.mark.contract

COMPANY = 'contract-company-a'
OTHER_COMPANY = 'contract-company-b'
YEAR = 2026
MONTH = 11


class _RecordingTable:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def put_item(self, **kwargs: Any) -> dict[str, Any]:
        return {}

    def batch_write_item(self, **kwargs: Any) -> dict[str, Any]:
        return {}

    def get_item(self, **kwargs: Any) -> dict[str, Any]:
        return {}

    def query(self, **kwargs: Any) -> dict[str, Any]:
        pk = kwargs['ExpressionAttributeValues'][':pk']
        sk_prefix = kwargs['ExpressionAttributeValues'][':sk']
        items = [
            item
            for (item_pk, item_sk), item in self.items.items()
            if item_pk == pk and item_sk.startswith(sk_prefix)
        ]
        return {'Items': items, 'LastEvaluatedKey': None}


def _make_record(
    *,
    company: str = COMPANY,
    service: str = 'llm',
    model: str = 'openai/gpt-4o-mini',
    units: int = 100,
    cost: str = '0.05',
    trace_id: str | None = None,
    used_for: str = 'chat',
    tokens_in: int = 50,
    tokens_out: int = 50,
    created_at: str | None = None,
    record_suffix: str | None = None,
) -> dict[str, Any]:
    trace = trace_id or str(uuid4())
    metadata = {'used_for': used_for, 'tokens_in': tokens_in, 'tokens_out': tokens_out}
    month_prefix = f'MONTH#{YEAR:04d}-{MONTH:02d}#'
    record_id = f'{month_prefix}{trace}{record_suffix or ""}'
    created = created_at or f'{YEAR:04d}-{MONTH:02d}-01T12:00:00Z'
    return {
        'pk': f'COMPANY#{company}',
        'sk': record_id,
        'record_id': record_id,
        'company_id': company,
        'currency': 'USD',
        'service': service,
        'model': model,
        'model_name': model,
        'units': str(units),
        'unit_count': str(units),
        'cost': cost,
        'estimated_cost': cost,
        'price': cost,
        'trace_id': trace,
        'created_at': created,
        'metadata': json.dumps(metadata),
    }


@pytest.fixture
def table() -> _RecordingTable:
    return _RecordingTable()


@pytest.fixture
def metering_read(table: _RecordingTable) -> MeteringRead:
    return DynamoMeteringRead(
        table=table,
        table_name=f'metering-read-contract-{id(table)}',
        price_table=load_price_table(),
        monthly_budget_usd='1000.00',
        reconcile_tolerance_percent=10,
        shared_cost_split='requests_and_runtime',
    )


def _populate_table(table: _RecordingTable, records: list[dict[str, Any]]) -> None:
    for record in records:
        table.items[(record['pk'], record['sk'])] = record


class _FixedBillSource:
    """Injected read-only provider-bill source for one company."""

    def __init__(self, totals: dict[str, Decimal]) -> None:
        self.totals = totals
        self.calls: list[tuple[str, int, int]] = []

    async def get_billed_total_usd(
        self, company_id: object, year: int, month: int
    ) -> Decimal | None:
        self.calls.append((str(company_id), year, month))
        return self.totals.get(str(company_id))


class _BillingExportStorage:
    """Read-only object storage containing seeded provider-bill exports."""

    def __init__(
        self,
        objects: dict[tuple[str, str], bytes],
        *,
        bucket: str = 'billing-exports',
        errors: dict[tuple[str, str], Exception] | None = None,
    ) -> None:
        self.objects = objects
        self.bucket = bucket
        self.errors = errors or {}
        self.calls: list[tuple[str, str, str]] = []

    async def get_object(self, company_id: object, key: str, **kwargs: Any) -> bytes:
        bucket = str(kwargs.get('bucket') or self.bucket)
        self.calls.append((str(company_id), key, bucket))
        identity = (str(company_id), key)
        error = self.errors.get(identity)
        if error is not None:
            raise error
        payload = self.objects.get(identity)
        if payload is None:
            raise FileNotFoundError(key)
        return payload


class _MissingObjectClientError(Exception):
    """Botocore-shaped missing-object error from the real S3 adapter."""

    def __init__(self) -> None:
        super().__init__('An error occurred (NoSuchKey) when calling the GetObject operation')
        self.response = {'Error': {'Code': 'NoSuchKey'}}


class _WrongBucketClientError(Exception):
    """Botocore-shaped misconfigured-bucket error that must fail loudly."""

    def __init__(self) -> None:
        super().__init__('An error occurred (NoSuchBucket) when calling the GetObject operation')
        self.response = {'Error': {'Code': 'NoSuchBucket'}}


def _bill_key(company: str = COMPANY) -> str:
    return f'{company}/billing/{YEAR:04d}-{MONTH:02d}.json'


def _read_with_bills(
    table: _RecordingTable, source: _FixedBillSource, *, tolerance: int = 10
) -> MeteringRead:
    return DynamoMeteringRead(
        table=table,
        table_name=f'metering-read-bills-{id(table)}',
        price_table=load_price_table(),
        monthly_budget_usd='1000.00',
        reconcile_tolerance_percent=tolerance,
        shared_cost_split='requests_and_runtime',
        provider_bill_source=source,
    )


class TestMeteringReadContract:
    async def test_get_monthly_summary_returns_correct_totals(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(cost='10.50', trace_id='trace-1'),
            _make_record(cost='20.75', trace_id='trace-2', service='embedding'),
            _make_record(cost='5.25', trace_id='trace-3'),
        ]
        _populate_table(table, records)

        summary = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)

        assert summary.total_usd == Decimal('36.50')
        assert summary.budget_usd == Decimal('1000.00')
        assert summary.budget_used_pct == pytest.approx(3.65, rel=1e-2)
        assert summary.currency == 'USD'

    async def test_get_monthly_summary_empty_month_returns_zero(
        self, metering_read: MeteringRead
    ) -> None:
        summary = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)

        assert summary.total_usd == Decimal('0')
        assert summary.budget_usd == Decimal('1000.00')
        assert summary.budget_used_pct == 0.0
        assert summary.currency == 'USD'
        assert summary.questions_answered == 0
        assert summary.documents_processed == 0
        assert summary.cost_per_question_usd is None

    async def test_get_service_breakdown_aggregates_by_service_with_shares(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(service='llm', cost='30.00', trace_id='trace-1'),
            _make_record(service='llm', cost='20.00', trace_id='trace-2'),
            _make_record(service='embedding', cost='50.00', trace_id='trace-3'),
        ]
        _populate_table(table, records)

        rows = await metering_read.get_service_breakdown(COMPANY, YEAR, MONTH)

        assert len(rows) == 2
        llm_row = next(r for r in rows if r.service == 'llm')
        embedding_row = next(r for r in rows if r.service == 'embedding')
        assert llm_row.cost_usd == Decimal('50.00')
        assert llm_row.usage == 200
        assert llm_row.share_pct == 50.0
        assert embedding_row.cost_usd == Decimal('50.00')
        assert embedding_row.usage == 100
        assert embedding_row.share_pct == 50.0

    async def test_get_model_breakdown_aggregates_by_model_with_tokens(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(
                model='openai/gpt-4o-mini',
                cost='15.00',
                trace_id='trace-1',
                used_for='chat',
                tokens_in=100,
                tokens_out=50,
            ),
            _make_record(
                model='openai/gpt-4o-mini',
                cost='10.00',
                trace_id='trace-2',
                used_for='chat',
                tokens_in=50,
                tokens_out=25,
            ),
            _make_record(
                model='anthropic/claude-3-haiku',
                cost='25.00',
                trace_id='trace-3',
                used_for='embedding',
                tokens_in=200,
                tokens_out=0,
            ),
        ]
        _populate_table(table, records)

        rows = await metering_read.get_model_breakdown(COMPANY, YEAR, MONTH)

        assert len(rows) == 2
        gpt_row = next(r for r in rows if r.model == 'openai/gpt-4o-mini')
        claude_row = next(r for r in rows if r.model == 'anthropic/claude-3-haiku')
        assert gpt_row.cost_usd == Decimal('25.00')
        assert gpt_row.calls == 2
        assert gpt_row.tokens_in == 150
        assert gpt_row.tokens_out == 75
        assert gpt_row.used_for == 'chat'
        assert claude_row.cost_usd == Decimal('25.00')
        assert claude_row.calls == 1
        assert claude_row.tokens_in == 200
        assert claude_row.tokens_out == 0
        assert claude_row.used_for == 'embedding'

    async def test_get_daily_series_returns_one_point_per_calendar_day(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(cost='10.00', trace_id='trace-1', created_at='2026-11-01T10:00:00Z'),
            _make_record(cost='15.00', trace_id='trace-2', created_at='2026-11-01T14:00:00Z'),
            _make_record(cost='20.00', trace_id='trace-3', created_at='2026-11-15T10:00:00Z'),
        ]
        _populate_table(table, records)

        series = await metering_read.get_daily_series(COMPANY, YEAR, MONTH)

        # November has 30 days
        assert len(series) == 30
        day1 = next(p for p in series if p.date == '2026-11-01')
        day15 = next(p for p in series if p.date == '2026-11-15')
        day30 = next(p for p in series if p.date == '2026-11-30')
        assert day1.cost_usd == Decimal('25.00')
        assert day15.cost_usd == Decimal('20.00')
        assert day30.cost_usd == Decimal('0')

    async def test_get_budget_status_computes_correctly_with_budget(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(cost='300.00', trace_id='trace-1'),
            _make_record(cost='200.00', trace_id='trace-2'),
        ]
        _populate_table(table, records)

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)

        assert status.monthly_budget_usd == Decimal('1000.00')
        assert status.current_spend_usd == Decimal('500.00')
        assert status.remaining_usd == Decimal('500.00')
        assert status.percent_used == 50.0
        assert status.is_over_budget is False

    async def test_get_budget_status_detects_over_budget(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(cost='600.00', trace_id='trace-1'),
            _make_record(cost='500.00', trace_id='trace-2'),
        ]
        _populate_table(table, records)

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)

        assert status.monthly_budget_usd == Decimal('1000.00')
        assert status.current_spend_usd == Decimal('1100.00')
        assert status.remaining_usd == Decimal('-100.00')
        assert status.percent_used == 110.0
        assert status.is_over_budget is True

    async def test_get_budget_status_without_budget_returns_nulls(
        self, table: _RecordingTable
    ) -> None:
        metering_read = DynamoMeteringRead(
            table=table,
            table_name=f'metering-read-no-budget-{id(table)}',
            price_table=load_price_table(),
            monthly_budget_usd=None,
        )
        records = [_make_record(cost='100.00', trace_id='trace-1')]
        _populate_table(table, records)

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)

        assert status.monthly_budget_usd is None
        assert status.current_spend_usd == Decimal('100.00')
        assert status.remaining_usd is None
        assert status.percent_used is None
        assert status.is_over_budget is False

    async def test_company_isolation(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        records = [
            _make_record(company=COMPANY, cost='100.00', trace_id='trace-a'),
            _make_record(company=OTHER_COMPANY, cost='200.00', trace_id='trace-b'),
        ]
        _populate_table(table, records)

        summary_a = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)
        summary_b = await metering_read.get_monthly_summary(OTHER_COMPANY, YEAR, MONTH)

        assert summary_a.total_usd == Decimal('100.00')
        assert summary_b.total_usd == Decimal('200.00')

        rows_a = await metering_read.get_service_breakdown(COMPANY, YEAR, MONTH)
        rows_b = await metering_read.get_service_breakdown(OTHER_COMPANY, YEAR, MONTH)

        assert sum(r.cost_usd for r in rows_a) == Decimal('100.00')
        assert sum(r.cost_usd for r in rows_b) == Decimal('200.00')


class TestMonthlyUsageDerivationContract:
    """The monthly summary derives usage figures from existing usage rows only."""

    async def test_counts_answered_questions_once_per_trace_and_documents_per_extraction(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        _populate_table(
            table,
            [
                _make_record(service='llm', trace_id='trace-1', cost='1.00'),
                _make_record(
                    service='llm', trace_id='trace-1', cost='0.50', record_suffix='-fallback'
                ),
                _make_record(service='llm', trace_id='trace-2', cost='2.00'),
                _make_record(service='extraction', trace_id='trace-3', cost='4.00'),
                _make_record(service='embedding', trace_id='trace-4', cost='1.00'),
            ],
        )

        summary = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)

        assert summary.total_usd == Decimal('8.50')
        assert summary.questions_answered == 2
        assert summary.documents_processed == 1
        assert summary.cost_per_question_usd == Decimal('1.750')

    async def test_no_answered_questions_leaves_cost_per_question_absent(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        _populate_table(
            table,
            [
                _make_record(service='extraction', trace_id='trace-1', cost='4.00'),
                _make_record(service='embedding', trace_id='trace-2', cost='1.00'),
            ],
        )

        summary = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)

        assert summary.questions_answered == 0
        assert summary.documents_processed == 1
        assert summary.cost_per_question_usd is None

    async def test_cost_per_question_rounds_half_up_to_three_places(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        _populate_table(table, [_make_record(service='llm', trace_id='trace-1', cost='0.0625')])

        summary = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)

        assert summary.cost_per_question_usd == Decimal('0.063')

    async def test_derived_figures_are_company_scoped(
        self, metering_read: MeteringRead, table: _RecordingTable
    ) -> None:
        _populate_table(
            table,
            [
                _make_record(company=COMPANY, service='llm', trace_id='trace-a', cost='1.00'),
                _make_record(company=OTHER_COMPANY, service='llm', trace_id='trace-b', cost='2.00'),
                _make_record(
                    company=OTHER_COMPANY, service='extraction', trace_id='trace-c', cost='3.00'
                ),
            ],
        )

        summary_a = await metering_read.get_monthly_summary(COMPANY, YEAR, MONTH)
        summary_b = await metering_read.get_monthly_summary(OTHER_COMPANY, YEAR, MONTH)

        assert (summary_a.questions_answered, summary_a.documents_processed) == (1, 0)
        assert summary_a.cost_per_question_usd == Decimal('1.000')
        assert (summary_b.questions_answered, summary_b.documents_processed) == (1, 1)
        assert summary_b.cost_per_question_usd == Decimal('2.000')


class TestProviderBillReconciliationContract:
    """Budget status reports the measured gap against the company's provider bill."""

    async def test_reports_gap_within_tolerance(self, table: _RecordingTable) -> None:
        _populate_table(table, [_make_record(service='llm', cost='90.00', trace_id='trace-1')])
        source = _FixedBillSource({COMPANY: Decimal('100.00')})
        metering_read = _read_with_bills(table, source)

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        reconciliation = status.reconciliation

        assert reconciliation is not None
        assert reconciliation.estimated_total_usd == Decimal('90.00')
        assert reconciliation.provider_billed_usd == Decimal('100.00')
        assert reconciliation.gap_percent == 10.0
        assert reconciliation.tolerance_percent == 10
        assert reconciliation.within_tolerance is True
        assert source.calls == [(COMPANY, YEAR, MONTH)]

    async def test_reports_gap_over_tolerance(self, table: _RecordingTable) -> None:
        _populate_table(table, [_make_record(service='llm', cost='90.00', trace_id='trace-1')])
        metering_read = _read_with_bills(table, _FixedBillSource({COMPANY: Decimal('80.00')}))

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        reconciliation = status.reconciliation

        assert reconciliation is not None
        assert reconciliation.gap_percent == 12.5
        assert reconciliation.tolerance_percent == 10
        assert reconciliation.within_tolerance is False

    async def test_missing_provider_bill_has_no_gap(self, table: _RecordingTable) -> None:
        _populate_table(table, [_make_record(service='llm', cost='90.00', trace_id='trace-1')])
        metering_read = _read_with_bills(table, _FixedBillSource({}))

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        reconciliation = status.reconciliation

        assert reconciliation is not None
        assert reconciliation.provider_billed_usd is None
        assert reconciliation.gap_percent is None
        assert reconciliation.within_tolerance is False
        assert reconciliation.tolerance_percent == 10

    async def test_zero_bill_is_present_with_no_gap(self, table: _RecordingTable) -> None:
        _populate_table(table, [_make_record(service='llm', cost='90.00', trace_id='trace-1')])
        metering_read = _read_with_bills(table, _FixedBillSource({COMPANY: Decimal('0')}))

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        reconciliation = status.reconciliation

        assert reconciliation is not None
        assert reconciliation.provider_billed_usd == Decimal('0')
        assert reconciliation.gap_percent is None
        assert reconciliation.within_tolerance is False

    async def test_gap_is_compared_with_tolerance_before_rounding(
        self, table: _RecordingTable
    ) -> None:
        # 9.10 / 90.90 * 100 = 10.011..., which displays as 10.0 but is still
        # over a 10% tolerance. Rounding before comparison would hide that.
        _populate_table(table, [_make_record(service='llm', cost='100.00', trace_id='trace-1')])
        metering_read = _read_with_bills(table, _FixedBillSource({COMPANY: Decimal('90.90')}))

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        reconciliation = status.reconciliation

        assert reconciliation is not None
        assert reconciliation.gap_percent == 10.0
        assert reconciliation.within_tolerance is False

    async def test_provider_bills_are_company_scoped(self, table: _RecordingTable) -> None:
        _populate_table(
            table,
            [
                _make_record(company=COMPANY, cost='90.00', trace_id='trace-a'),
                _make_record(company=OTHER_COMPANY, cost='180.00', trace_id='trace-b'),
            ],
        )
        source = _FixedBillSource({COMPANY: Decimal('100.00'), OTHER_COMPANY: Decimal('200.00')})
        metering_read = _read_with_bills(table, source)

        status_a = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        status_b = await metering_read.get_budget_status(OTHER_COMPANY, YEAR, MONTH)

        assert status_a.reconciliation is not None
        assert status_a.reconciliation.provider_billed_usd == Decimal('100.00')
        assert status_b.reconciliation is not None
        assert status_b.reconciliation.provider_billed_usd == Decimal('200.00')

    async def test_disabled_metering_does_not_read_the_provider_bill(
        self, table: _RecordingTable
    ) -> None:
        _populate_table(table, [_make_record(cost='90.00', trace_id='trace-1')])
        source = _FixedBillSource({COMPANY: Decimal('100.00')})
        metering_read = DynamoMeteringRead(
            table=table,
            table_name=f'metering-read-disabled-{id(table)}',
            price_table=load_price_table(),
            enabled=False,
            provider_bill_source=source,
        )

        status = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)

        assert source.calls == []
        assert status.reconciliation is not None
        assert status.reconciliation.provider_billed_usd is None
        assert status.reconciliation.gap_percent is None


class TestBillingExportBillSourceContract:
    """Provider bills come from the existing company-scoped billing export."""

    async def test_reads_company_scoped_bill_export_without_a_new_paid_query(
        self, table: _RecordingTable
    ) -> None:
        _populate_table(table, [_make_record(cost='90.00', trace_id='trace-1')])
        storage = _BillingExportStorage(
            {
                (
                    COMPANY,
                    _bill_key(COMPANY),
                ): json.dumps({'provider_billed_usd': '100.00'}).encode(),
                (
                    OTHER_COMPANY,
                    _bill_key(OTHER_COMPANY),
                ): json.dumps({'provider_billed_usd': '200.00'}).encode(),
            }
        )
        source = BillingExportBillSource(
            object_storage=storage, bucket='billing-exports', prefix='billing'
        )
        metering_read = _read_with_bills(table, source)

        status_a = await metering_read.get_budget_status(COMPANY, YEAR, MONTH)
        status_b = await metering_read.get_budget_status(OTHER_COMPANY, YEAR, MONTH)

        assert status_a.reconciliation is not None
        assert status_a.reconciliation.provider_billed_usd == Decimal('100.00')
        assert status_a.reconciliation.gap_percent == 10.0
        assert status_b.reconciliation is not None
        assert status_b.reconciliation.provider_billed_usd == Decimal('200.00')
        assert storage.calls == [
            (COMPANY, _bill_key(COMPANY), 'billing-exports'),
            (OTHER_COMPANY, _bill_key(OTHER_COMPANY), 'billing-exports'),
        ]

    async def test_missing_export_is_an_absent_bill(self) -> None:
        storage = _BillingExportStorage({})
        source = BillingExportBillSource(object_storage=storage, bucket='billing-exports')

        total = await source.get_billed_total_usd(COMPANY, YEAR, MONTH)

        assert total is None
        assert storage.calls == [(COMPANY, _bill_key(COMPANY), 'billing-exports')]

    async def test_empty_export_is_an_absent_bill(self) -> None:
        storage = _BillingExportStorage({(COMPANY, _bill_key(COMPANY)): b''})
        source = BillingExportBillSource(object_storage=storage, bucket='billing-exports')

        total = await source.get_billed_total_usd(COMPANY, YEAR, MONTH)

        assert total is None

    async def test_missing_object_client_error_is_an_absent_bill(self) -> None:
        storage = _BillingExportStorage(
            {}, errors={(COMPANY, _bill_key(COMPANY)): _MissingObjectClientError()}
        )
        source = BillingExportBillSource(object_storage=storage, bucket='billing-exports')

        total = await source.get_billed_total_usd(COMPANY, YEAR, MONTH)

        assert total is None

    async def test_wrong_bucket_fails_loudly(self) -> None:
        storage = _BillingExportStorage(
            {}, errors={(COMPANY, _bill_key(COMPANY)): _WrongBucketClientError()}
        )
        source = BillingExportBillSource(object_storage=storage, bucket='billing-exports')

        with pytest.raises(_WrongBucketClientError):
            await source.get_billed_total_usd(COMPANY, YEAR, MONTH)

    async def test_malformed_export_fails_loudly(self) -> None:
        storage = _BillingExportStorage({(COMPANY, _bill_key(COMPANY)): b'not-json'})
        source = BillingExportBillSource(object_storage=storage, bucket='billing-exports')

        with pytest.raises(ValueError, match='billing export'):
            await source.get_billed_total_usd(COMPANY, YEAR, MONTH)
