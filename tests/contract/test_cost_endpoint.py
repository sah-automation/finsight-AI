"""Contract tests for the ``GET /cost/*`` endpoints (issue #407)."""

from __future__ import annotations

import calendar
import json
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.adapters.metering.dynamo_metering_read import DynamoMeteringRead
from finsight.core.config import Environment, load_config, reset_config
from finsight.core.config.price_table import load_price_table
from finsight.domain.value_objects.reconciliation_status import ReconciliationStatus
from finsight.entrypoints.api import cost
from finsight.entrypoints.api.app import create_app

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
OTHER_COMPANY = '7e1a0000-0000-4000-8000-000000000002'

HEADERS_EXECUTIVE = {'x-company-id': COMPANY, 'x-role': 'executive_leadership'}
HEADERS_OTHER_EXECUTIVE = {'x-company-id': OTHER_COMPANY, 'x-role': 'executive_leadership'}
HEADERS_COMPANY_ADMIN = {'x-company-id': COMPANY, 'x-role': 'company_admin'}
HEADERS_FINANCE = {'x-company-id': COMPANY, 'x-role': 'corporate_finance_planners'}
HEADERS_AUDIT = {'x-company-id': COMPANY, 'x-role': 'audit_compliance'}

COST_ENDPOINTS = (
    '/cost/summary',
    '/cost/by-service',
    '/cost/by-model',
    '/cost/daily',
    '/cost/budget',
)


def _within_tolerance_reconciliation() -> ReconciliationStatus:
    return ReconciliationStatus(
        estimated_total_usd=Decimal('100.00'),
        provider_billed_usd=Decimal('100.00'),
        gap_percent=0.0,
        tolerance_percent=10,
        within_tolerance=True,
    )


class _MeteringReadRepository:
    def __init__(
        self,
        records: list[dict[str, Any]],
        *,
        reconciliation: ReconciliationStatus | None = None,
        summary_overrides: dict[str, Any] | None = None,
    ) -> None:
        self.records = records
        self.company_id: str | None = None
        self.year: int | None = None
        self.month: int | None = None
        self.calls: dict[str, int] = {}
        self.reconciliation = reconciliation or _within_tolerance_reconciliation()
        self.summary_overrides = summary_overrides or {}

    def _make_summary(self, method: str, year: int, month: int) -> Any:
        self.calls[method] = self.calls.get(method, 0) + 1
        self.year = year
        self.month = month

        # Filter records for this company/month
        month_prefix = f'MONTH#{year:04d}-{month:02d}#'
        filtered = [
            r
            for r in self.records
            if str(r.get('company_id')) == str(self.company_id)
            and str(r.get('sk', '')).startswith(month_prefix)
        ]

        return filtered

    async def get_monthly_summary(self, company_id: Any, year: int, month: int) -> Any:
        self.company_id = str(company_id)
        filtered = self._make_summary('get_monthly_summary', year, month)
        total = sum(Decimal(str(r.get('cost') or r.get('estimated_cost') or '0')) for r in filtered)
        llm_rows = [r for r in filtered if str(r.get('service')) == 'llm']
        questions_answered = len({str(r.get('trace_id')) for r in llm_rows})
        documents_processed = sum(1 for r in filtered if str(r.get('service')) == 'extraction')
        llm_cost = sum(
            (Decimal(str(r.get('cost') or r.get('estimated_cost') or '0')) for r in llm_rows),
            Decimal('0'),
        )
        cost_per_question = (
            (llm_cost / questions_answered).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
            if questions_answered
            else None
        )
        fields: dict[str, Any] = {
            'total_usd': total,
            'budget_usd': Decimal('1000.00'),
            'budget_used_pct': float(total / Decimal('1000.00') * 100) if total > 0 else 0.0,
            'currency': 'USD',
            'questions_answered': questions_answered,
            'documents_processed': documents_processed,
            'cost_per_question_usd': cost_per_question,
        }
        fields.update(self.summary_overrides)
        return SimpleNamespace(**fields)

    async def get_service_breakdown(self, company_id: Any, year: int, month: int) -> Any:
        self.company_id = str(company_id)
        filtered = self._make_summary('get_service_breakdown', year, month)

        service_totals: dict[str, Decimal] = {}
        service_usage: dict[str, int] = {}
        for record in filtered:
            service = record.get('service') or 'unknown'
            cost = Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))
            units = int(record.get('units') or record.get('unit_count') or 0)
            service_totals[service] = service_totals.get(service, Decimal('0')) + cost
            service_usage[service] = service_usage.get(service, 0) + units

        total_cost = sum(service_totals.values())
        rows = []
        for service, cost in sorted(service_totals.items()):
            share_pct = float(cost / total_cost * 100) if total_cost > 0 else 0.0
            rows.append(
                SimpleNamespace(
                    service=service,
                    usage=service_usage[service],
                    cost_usd=cost,
                    share_pct=round(share_pct, 1),
                )
            )
        return rows

    async def get_model_breakdown(self, company_id: Any, year: int, month: int) -> Any:
        self.company_id = str(company_id)
        filtered = self._make_summary('get_model_breakdown', year, month)

        model_data: dict[str, dict[str, Any]] = {}
        for record in filtered:
            model = record.get('model') or 'unknown'
            cost = Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))
            metadata_str = record.get('metadata', '{}')
            try:
                metadata = (
                    json.loads(metadata_str) if isinstance(metadata_str, str) else metadata_str
                )
            except (json.JSONDecodeError, TypeError):
                metadata = {}
            tokens_in = int(metadata.get('tokens_in', metadata.get('input_tokens', 0)))
            tokens_out = int(metadata.get('tokens_out', metadata.get('output_tokens', 0)))
            used_for = metadata.get('used_for', metadata.get('purpose', 'unknown'))

            if model not in model_data:
                model_data[model] = {
                    'cost': Decimal('0'),
                    'calls': 0,
                    'tokens_in': 0,
                    'tokens_out': 0,
                    'used_for': set(),
                }
            model_data[model]['cost'] += cost
            model_data[model]['calls'] += 1
            model_data[model]['tokens_in'] += tokens_in
            model_data[model]['tokens_out'] += tokens_out
            model_data[model]['used_for'].add(used_for)

        rows = []
        for model, data in sorted(model_data.items()):
            used_for_str = ', '.join(sorted(data['used_for'])) if data['used_for'] else 'unknown'
            rows.append(
                SimpleNamespace(
                    model=model,
                    used_for=used_for_str,
                    calls=data['calls'],
                    tokens_in=data['tokens_in'],
                    tokens_out=data['tokens_out'],
                    cost_usd=data['cost'],
                )
            )
        return rows

    async def get_daily_series(self, company_id: Any, year: int, month: int) -> Any:
        self.company_id = str(company_id)
        filtered = self._make_summary('get_daily_series', year, month)

        daily_totals: dict[str, Decimal] = {}
        for record in filtered:
            created_at = record.get('created_at')
            if created_at:
                try:
                    dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    day_key = dt.date().isoformat()
                    cost = Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))
                    daily_totals[day_key] = daily_totals.get(day_key, Decimal('0')) + cost
                except (ValueError, TypeError):
                    continue

        _, num_days = calendar.monthrange(year, month)
        series = []
        for day in range(1, num_days + 1):
            date_str = f'{year:04d}-{month:02d}-{day:02d}'
            series.append(
                SimpleNamespace(date=date_str, cost_usd=daily_totals.get(date_str, Decimal('0')))
            )
        return series

    async def get_budget_status(self, company_id: Any, year: int, month: int) -> Any:
        self.company_id = str(company_id)
        filtered = self._make_summary('get_budget_status', year, month)
        current_spend = sum(
            Decimal(str(r.get('cost') or r.get('estimated_cost') or '0')) for r in filtered
        )
        budget = Decimal('1000.00')
        remaining = budget - current_spend
        percent_used = float(current_spend / budget * 100) if budget > 0 else None
        return SimpleNamespace(
            monthly_budget_usd=budget,
            current_spend_usd=current_spend,
            remaining_usd=remaining,
            percent_used=percent_used,
            is_over_budget=current_spend > budget,
            reconcile_tolerance_percent=10,
            reconciliation=self.reconciliation,
        )


def _make_record(
    *,
    company_id: str = COMPANY,
    service: str = 'llm',
    model: str = 'openai/gpt-4o-mini',
    units: int = 100,
    cost: str = '10.00',
    trace_id: str | None = None,
    used_for: str = 'chat',
    tokens_in: int = 50,
    tokens_out: int = 50,
    created_at: str | None = None,
    year: int = 2026,
    month: int = 11,
) -> dict[str, Any]:
    trace = trace_id or str(uuid4())
    metadata = {'used_for': used_for, 'tokens_in': tokens_in, 'tokens_out': tokens_out}
    month_prefix = f'MONTH#{year:04d}-{month:02d}#'
    record_id = f'{month_prefix}{trace}'
    created = created_at or f'{year:04d}-{month:02d}-01T12:00:00Z'
    return {
        'pk': f'COMPANY#{company_id}',
        'sk': record_id,
        'record_id': record_id,
        'company_id': company_id,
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
def api(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    # Create test records for November 2026
    records = [
        _make_record(
            service='llm', cost='30.00', trace_id='trace-1', created_at='2026-11-01T10:00:00Z'
        ),
        _make_record(
            service='llm', cost='20.00', trace_id='trace-2', created_at='2026-11-01T14:00:00Z'
        ),
        _make_record(
            service='embedding', cost='50.00', trace_id='trace-3', created_at='2026-11-15T10:00:00Z'
        ),
    ]

    metering_read = _MeteringReadRepository(records)
    container = SimpleNamespace(metering_read=metering_read)

    def _get_container_stub(*args: object, **kwargs: object) -> SimpleNamespace:
        return container

    monkeypatch.setattr(cost, 'get_container', _get_container_stub)

    app = FastAPI()
    app.include_router(cost.router)
    with TestClient(app) as client:
        yield client, app, metering_read
    reset_config()


def test_get_cost_summary_returns_200_with_all_fields(api: Any) -> None:
    client, _, repo = api

    response = client.get('/cost/summary', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        'contract_version',
        'month',
        'total_usd',
        'budget_usd',
        'budget_used_pct',
        'currency',
        'questions_answered',
        'documents_processed',
        'cost_per_question_usd',
    }
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    assert body['total_usd'] == '100.00'
    assert body['budget_usd'] == '1000.00'
    assert body['budget_used_pct'] == 10.0
    assert body['currency'] == 'USD'
    assert body['questions_answered'] == 2
    assert body['documents_processed'] == 0
    assert body['cost_per_question_usd'] == '25.000'
    assert repo.company_id == COMPANY


def test_summary_scopes_data_to_the_request_company(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/cost/summary', params={'month': '2026-11'}, headers=HEADERS_OTHER_EXECUTIVE
    )

    assert response.status_code == 200
    body = response.json()
    assert repo.company_id == OTHER_COMPANY
    assert body['total_usd'] in ('0', '0.00')
    assert body['questions_answered'] == 0
    assert body['documents_processed'] == 0
    assert body['cost_per_question_usd'] is None


def test_summary_omits_cost_per_question_when_no_questions_answered(api: Any) -> None:
    client, _, repo = api
    repo.summary_overrides = {
        'questions_answered': 0,
        'documents_processed': 1,
        'cost_per_question_usd': None,
    }

    response = client.get('/cost/summary', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    body = response.json()
    assert body['questions_answered'] == 0
    assert body['documents_processed'] == 1
    assert body['cost_per_question_usd'] is None


def test_get_cost_by_service_returns_200_with_items_and_total(api: Any) -> None:
    client, _, _repo = api

    response = client.get(
        '/cost/by-service', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'contract_version', 'month', 'items', 'total_usd'}
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    assert body['total_usd'] == '100.00'
    assert len(body['items']) == 2
    services = {item['service']: item for item in body['items']}
    assert services['llm']['cost_usd'] == '50.00'
    assert services['llm']['usage'] == 200
    assert services['llm']['share_pct'] == 50.0
    assert services['embedding']['cost_usd'] == '50.00'
    assert services['embedding']['usage'] == 100
    assert services['embedding']['share_pct'] == 50.0


def test_get_cost_by_model_returns_200_with_items_and_total(api: Any) -> None:
    client, _, _repo = api

    response = client.get('/cost/by-model', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'contract_version', 'month', 'items', 'total_usd'}
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    assert body['total_usd'] == '100.00'
    assert len(body['items']) == 1  # all use openai/gpt-4o-mini
    item = body['items'][0]
    assert item['model'] == 'openai/gpt-4o-mini'
    assert item['used_for'] == 'chat'
    assert item['calls'] == 3
    assert item['tokens_in'] == 150
    assert item['tokens_out'] == 150
    assert item['cost_usd'] == '100.00'


def test_get_cost_daily_returns_200_with_30_points_for_november(api: Any) -> None:
    client, _, _repo = api

    response = client.get('/cost/daily', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'contract_version', 'month', 'items'}
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    # November has 30 days
    assert len(body['items']) == 30
    day1 = next(item for item in body['items'] if item['date'] == '2026-11-01')
    day15 = next(item for item in body['items'] if item['date'] == '2026-11-15')
    day30 = next(item for item in body['items'] if item['date'] == '2026-11-30')
    assert day1['cost_usd'] == '50.00'
    assert day15['cost_usd'] == '50.00'
    assert day30['cost_usd'] == '0'


def test_get_cost_budget_returns_200_with_budget_status(api: Any) -> None:
    client, _, _repo = api

    response = client.get('/cost/budget', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        'contract_version',
        'month',
        'monthly_budget_usd',
        'current_spend_usd',
        'remaining_usd',
        'percent_used',
        'is_over_budget',
        'reconcile_tolerance_percent',
        'reconciliation',
    }
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    assert body['monthly_budget_usd'] == '1000.00'
    assert body['current_spend_usd'] == '100.00'
    assert body['remaining_usd'] == '900.00'
    assert body['percent_used'] == 10.0
    assert body['is_over_budget'] is False
    assert body['reconciliation'] == {
        'estimated_total_usd': '100.00',
        'provider_billed_usd': '100.00',
        'gap_percent': 0.0,
        'tolerance_percent': 10,
        'within_tolerance': True,
    }


@pytest.mark.parametrize(
    ('reconciliation', 'expected'),
    [
        (
            ReconciliationStatus(
                estimated_total_usd=Decimal('90.00'),
                provider_billed_usd=Decimal('100.00'),
                gap_percent=10.0,
                tolerance_percent=10,
                within_tolerance=True,
            ),
            {
                'estimated_total_usd': '90.00',
                'provider_billed_usd': '100.00',
                'gap_percent': 10.0,
                'tolerance_percent': 10,
                'within_tolerance': True,
            },
        ),
        (
            ReconciliationStatus(
                estimated_total_usd=Decimal('112.50'),
                provider_billed_usd=Decimal('100.00'),
                gap_percent=12.5,
                tolerance_percent=10,
                within_tolerance=False,
            ),
            {
                'estimated_total_usd': '112.50',
                'provider_billed_usd': '100.00',
                'gap_percent': 12.5,
                'tolerance_percent': 10,
                'within_tolerance': False,
            },
        ),
        (
            ReconciliationStatus.no_bill(Decimal('100.00'), 10),
            {
                'estimated_total_usd': '100.00',
                'provider_billed_usd': None,
                'gap_percent': None,
                'tolerance_percent': 10,
                'within_tolerance': False,
            },
        ),
    ],
)
def test_budget_publishes_all_reconciliation_states(
    api: Any, reconciliation: ReconciliationStatus, expected: dict[str, Any]
) -> None:
    client, _, repo = api
    repo.reconciliation = reconciliation

    response = client.get('/cost/budget', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    assert response.json()['reconciliation'] == expected


@pytest.mark.parametrize('endpoint', COST_ENDPOINTS)
def test_missing_month_param_returns_422(api: Any, endpoint: str) -> None:
    client, _, _ = api

    response = client.get(endpoint, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 422


@pytest.mark.parametrize('endpoint', COST_ENDPOINTS)
@pytest.mark.parametrize('month', ['2026-13', '26-11', 'november-2026'])
def test_invalid_month_format_returns_422(api: Any, endpoint: str, month: str) -> None:
    client, _, _ = api

    response = client.get(endpoint, params={'month': month}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 422


def test_future_month_returns_zeros(api: Any) -> None:
    client, _, _ = api

    response = client.get('/cost/summary', params={'month': '2030-01'}, headers=HEADERS_EXECUTIVE)

    assert response.status_code == 200
    body = response.json()
    assert body['total_usd'] == '0'
    assert body['budget_used_pct'] == 0.0


def test_executive_leadership_gets_200(api: Any) -> None:
    client, _, repo = api

    for endpoint in (
        '/cost/summary',
        '/cost/by-service',
        '/cost/by-model',
        '/cost/daily',
        '/cost/budget',
    ):
        response = client.get(endpoint, params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE)
        assert response.status_code == 200, f'{endpoint} failed for executive_leadership'
    assert repo.calls['get_monthly_summary'] >= 1


def test_company_admin_returns_403(api: Any) -> None:
    client, _, _repo = api

    for endpoint in (
        '/cost/summary',
        '/cost/by-service',
        '/cost/by-model',
        '/cost/daily',
        '/cost/budget',
    ):
        response = client.get(endpoint, params={'month': '2026-11'}, headers=HEADERS_COMPANY_ADMIN)
        assert response.status_code == 403, f'{endpoint} should return 403 for company_admin'
    assert _repo.calls.get('get_monthly_summary', 0) == 0


def test_corporate_finance_planners_returns_403(api: Any) -> None:
    client, _, _repo = api

    for endpoint in (
        '/cost/summary',
        '/cost/by-service',
        '/cost/by-model',
        '/cost/daily',
        '/cost/budget',
    ):
        response = client.get(endpoint, params={'month': '2026-11'}, headers=HEADERS_FINANCE)
        assert response.status_code == 403, f'{endpoint} should return 403 for finance'
    assert _repo.calls.get('get_monthly_summary', 0) == 0


def test_audit_compliance_returns_403(api: Any) -> None:
    client, _, _repo = api

    for endpoint in (
        '/cost/summary',
        '/cost/by-service',
        '/cost/by-model',
        '/cost/daily',
        '/cost/budget',
    ):
        response = client.get(endpoint, params={'month': '2026-11'}, headers=HEADERS_AUDIT)
        assert response.status_code == 403, f'{endpoint} should return 403 for audit'
    assert _repo.calls.get('get_monthly_summary', 0) == 0


def test_share_pct_sums_to_100(api: Any) -> None:
    client, _, _ = api

    response = client.get(
        '/cost/by-service', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE
    )

    assert response.status_code == 200
    body = response.json()
    total_share = sum(item['share_pct'] for item in body['items'])
    assert abs(total_share - 100.0) < 0.1, f'Share percentages sum to {total_share}, not 100'


def test_missing_identity_returns_403(api: Any) -> None:
    client, _, _ = api

    for endpoint in COST_ENDPOINTS:
        response = client.get(endpoint, params={'month': '2026-11'})
        assert response.status_code == 403, f'{endpoint} should require identity'
        assert response.json()['detail'] == 'Authenticated identity is required.'


def test_openapi_schema_publishes_cost_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    schema = create_app().openapi()

    for endpoint in COST_ENDPOINTS:
        assert endpoint in schema['paths']
        operation = schema['paths'][endpoint]['get']
        assert operation['operationId'].startswith('get_cost_')
        parameters = {p['name']: p for p in operation['parameters']}
        assert 'month' in parameters
        assert parameters['month']['required'] is True
        assert parameters['month']['schema']['pattern'] == '^\\d{4}-\\d{2}$'

    reset_config()


class _CostMemoryTable:
    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.items = {(record['pk'], record['sk']): record for record in records}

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
        return {'Items': items}


class _CompanyBillSource:
    async def get_billed_total_usd(self, company_id: object, year: int, month: int) -> Decimal:
        return Decimal('100.00')


def _seed_env_from_example(monkeypatch: pytest.MonkeyPatch) -> None:
    env_example = Path(__file__).resolve().parents[2] / '.env.example'
    for raw_line in env_example.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        monkeypatch.setenv(key.strip(), value.split('  #', 1)[0].strip())


@pytest.mark.parametrize(
    ('environment', 'expected_bucket'),
    [
        (Environment.DEVELOPMENT, 'finsight-dev-billing-exports'),
        (Environment.STAGING, 'billing-exports'),
    ],
)
def test_budget_reconciliation_uses_pilot_and_standard_config_paths(
    monkeypatch: pytest.MonkeyPatch, environment: Environment, expected_bucket: str
) -> None:
    _seed_env_from_example(monkeypatch)
    reset_config()
    config = load_config(environment)
    assert config.metering.billing_export_bucket == expected_bucket

    table = _CostMemoryTable([_make_record(cost='90.00', trace_id='trace-config')])
    metering_read = DynamoMeteringRead(
        config=config,
        table=table,
        price_table=load_price_table(),
        enabled=True,
        monthly_budget_usd='1000.00',
        provider_bill_source=_CompanyBillSource(),
    )

    def _get_container_stub(*args: object, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(metering_read=metering_read)

    monkeypatch.setattr(cost, 'get_container', _get_container_stub)
    app = FastAPI()
    app.include_router(cost.router)

    try:
        with TestClient(app) as client:
            response = client.get(
                '/cost/budget', params={'month': '2026-11'}, headers=HEADERS_EXECUTIVE
            )
    finally:
        reset_config()

    assert response.status_code == 200
    reconciliation = response.json()['reconciliation']
    assert reconciliation['gap_percent'] == 10.0
    assert reconciliation['tolerance_percent'] == config.metering.reconcile_tolerance_percent
    assert reconciliation['within_tolerance'] is True
