"""DynamoDB metering read adapter."""

from __future__ import annotations

import calendar
import json
import logging
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

import boto3  # type: ignore[import-untyped]

from finsight.domain.ports.metering_read import MeteringRead
from finsight.domain.value_objects.cost_summary import (
    BudgetStatus,
    DailyCostPoint,
    ModelCostRow,
    MonthlyCostSummary,
    ServiceCostRow,
)

from ._metering_derivation import build_reconciliation, derive_usage_figures

if TYPE_CHECKING:
    from finsight.domain.ports.provider_bill_source import ProviderBillSource

from ._metering_helpers import (
    _DEFAULT_TABLE_NAME,
    _TABLES,
    _coerce_price_table,
    _config_value,
    _first,
    _is_table,
    _maybe_await,
    _resolve_config,
    _resolve_switches_enabled,
    _text,
)

_LOGGER = logging.getLogger(__name__)

_LOGGER = logging.getLogger(__name__)


class DynamoMeteringRead(MeteringRead):
    """Read adapter for metering data in DynamoDB.

    Queries the metering table with partition key COMPANY#{company_id}
    and sort key prefix MONTH#{YYYY-MM}# to retrieve all usage records
    for a given company and month. Aggregations are performed in Python
    since DynamoDB doesn't support server-side aggregation.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.config = _resolve_config(*args, **kwargs)
        config = self.config

        self.table_name = (
            _text(
                _first(
                    kwargs,
                    'table_name',
                    'metering_table',
                    'name',
                    default=None,
                )
                or _config_value(config, 'table_name', default=_DEFAULT_TABLE_NAME)
            ).strip()
            or _DEFAULT_TABLE_NAME
        )

        self.price_table = _coerce_price_table(
            _first(kwargs, 'price_table', 'prices', default=None)
            or _config_value(config, 'price_table', default=None)
        )
        self.currency = getattr(self.price_table, 'currency', None) or _config_value(
            config, 'currency', default='USD'
        )

        raw_enabled = _first(kwargs, 'enabled', 'metering_enabled', default=None)
        self.enabled = (
            _resolve_switches_enabled(config) if raw_enabled is None else bool(raw_enabled)
        )
        self.metering_enabled = self.enabled

        self.table = None
        self.resource = None
        candidate = _first(
            kwargs,
            'table',
            'dynamodb_table',
            'resource',
            'dynamodb',
            'dynamodb_resource',
            'dynamodb_client',
            'client',
            default=None,
        )
        self.table_injected = candidate is not None
        if _is_table(candidate):
            self.table = candidate
        elif candidate is not None:
            self._attach_resource(candidate)

        if self.table is None:
            try:
                resource = boto3.resource('dynamodb')
                self.table = resource.Table(self.table_name)
                self.resource = resource
            except Exception as exc:  # pragma: no cover
                _LOGGER.debug('metering dynamodb resource unavailable: %s', exc)
                self.table = None

        self._memory = _TABLES.setdefault(self.table_name, {})

        # Budget configuration (per company)
        raw_budget = _first(kwargs, 'monthly_budget_usd', default=None)
        self.monthly_budget_usd = (
            raw_budget
            if raw_budget is not None
            else _config_value(config, 'monthly_budget_usd', default=None)
        )
        if self.monthly_budget_usd is not None:
            try:
                self.monthly_budget_usd = Decimal(str(self.monthly_budget_usd))
            except (InvalidOperation, TypeError, ValueError):
                self.monthly_budget_usd = None

        # Reconciliation tolerance
        raw_reconcile = _first(kwargs, 'reconcile_tolerance_percent', default=None)
        self.reconcile_tolerance_percent = (
            raw_reconcile
            if raw_reconcile is not None
            else _config_value(config, 'reconcile_tolerance_percent', default=10)
        )

        # Read-only provider bill source, injected by composition
        self.provider_bill_source: ProviderBillSource | None = _first(
            kwargs, 'provider_bill_source', 'bill_source', default=None
        )

        # Shared cost split mode
        raw_split = _first(kwargs, 'shared_cost_split', default=None)
        self.shared_cost_split = (
            raw_split
            if raw_split is not None
            else _config_value(config, 'shared_cost_split', default='requests_and_runtime')
        )

    def _attach_resource(self, candidate: Any) -> None:
        try:
            if hasattr(candidate, 'Table'):
                self.resource = candidate
                self.table = candidate.Table(self.table_name)
            elif hasattr(candidate, 'resource'):
                self.resource = candidate.resource('dynamodb')
                self.table = self.resource.Table(self.table_name)
        except Exception as exc:
            _LOGGER.warning('metering table is unavailable: %s', exc)
            self.table = None

    async def get_monthly_summary(
        self, company_id: object, year: int, month: int
    ) -> MonthlyCostSummary:
        """Return total spend, budget, budget usage %, and currency for the month."""
        records = await self._fetch_month_records(company_id, year, month)
        total: Decimal = sum(
            (Decimal(str(r.get('cost') or r.get('estimated_cost') or '0')) for r in records),
            Decimal('0'),
        )

        budget = self.monthly_budget_usd
        budget_used_pct = None
        if budget is not None and budget > 0:
            budget_used_pct = float(total / budget * 100)

        questions, documents, cost_per_question = derive_usage_figures(records)
        return MonthlyCostSummary(
            total_usd=total,
            budget_usd=budget,
            budget_used_pct=budget_used_pct,
            currency=self.currency,
            questions_answered=questions,
            documents_processed=documents,
            cost_per_question_usd=cost_per_question,
        )

    async def get_service_breakdown(
        self, company_id: object, year: int, month: int
    ) -> list[ServiceCostRow]:
        """Return costs aggregated by service with share percentages."""
        records = await self._fetch_month_records(company_id, year, month)

        # Aggregate by service
        service_totals: dict[str, Decimal] = defaultdict(Decimal)
        service_usage: dict[str, int] = defaultdict(int)

        for record in records:
            service = record.get('service') or 'unknown'
            cost = Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))
            units = int(record.get('units') or record.get('unit_count') or 0)
            service_totals[service] += cost
            service_usage[service] += units

        total_cost = sum(service_totals.values())

        rows = []
        for service, cost in sorted(service_totals.items()):
            share_pct = float(cost / total_cost * 100) if total_cost > 0 else 0.0
            rows.append(
                ServiceCostRow(
                    service=service,
                    usage=service_usage[service],
                    cost_usd=cost,
                    share_pct=round(share_pct, 1),
                )
            )

        return rows

    async def get_model_breakdown(
        self, company_id: object, year: int, month: int
    ) -> list[ModelCostRow]:
        """Return costs aggregated by model with token counts."""
        records = await self._fetch_month_records(company_id, year, month)

        # Aggregate by model
        model_data: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                'cost': Decimal('0'),
                'calls': 0,
                'tokens_in': 0,
                'tokens_out': 0,
                'used_for': set(),
            }
        )

        for record in records:
            model = _text(record.get('model')) or 'unknown'
            cost = Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))
            metadata_str = record.get('metadata', '{}')

            # Parse metadata for token counts and used_for
            try:
                metadata = (
                    json.loads(metadata_str) if isinstance(metadata_str, str) else metadata_str
                )
            except (json.JSONDecodeError, TypeError):
                metadata = {}

            tokens_in = int(metadata.get('tokens_in', metadata.get('input_tokens', 0)))
            tokens_out = int(metadata.get('tokens_out', metadata.get('output_tokens', 0)))
            used_for = metadata.get('used_for', metadata.get('purpose', 'unknown'))

            model_data[model]['cost'] += cost
            model_data[model]['calls'] += 1
            model_data[model]['tokens_in'] += tokens_in
            model_data[model]['tokens_out'] += tokens_out
            model_data[model]['used_for'].add(used_for)

        rows = []
        for model, data in sorted(model_data.items()):
            used_for_str = ', '.join(sorted(data['used_for'])) if data['used_for'] else 'unknown'
            rows.append(
                ModelCostRow(
                    model=model,
                    used_for=used_for_str,
                    calls=data['calls'],
                    tokens_in=data['tokens_in'],
                    tokens_out=data['tokens_out'],
                    cost_usd=data['cost'],
                )
            )

        return rows

    async def get_daily_series(
        self, company_id: object, year: int, month: int
    ) -> list[DailyCostPoint]:
        """Return daily spend for each calendar day in the month (28-31 points)."""
        records = await self._fetch_month_records(company_id, year, month)

        # Aggregate by day
        daily_totals: dict[str, Decimal] = defaultdict(Decimal)
        for record in records:
            created_at = record.get('created_at')
            if created_at:
                try:
                    dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    day_key = dt.date().isoformat()  # YYYY-MM-DD
                    cost = Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))
                    daily_totals[day_key] += cost
                except (ValueError, TypeError):
                    continue

        # Generate all days in month
        _, num_days = calendar.monthrange(year, month)
        series = []
        for day in range(1, num_days + 1):
            date_str = f'{year:04d}-{month:02d}-{day:02d}'
            series.append(
                DailyCostPoint(date=date_str, cost_usd=daily_totals.get(date_str, Decimal('0')))
            )

        return series

    async def get_budget_status(self, company_id: object, year: int, month: int) -> BudgetStatus:
        """Return budget status including remaining amount and over-budget flag."""
        records = await self._fetch_month_records(company_id, year, month)
        current_spend: Decimal = sum(
            (Decimal(str(r.get('cost') or r.get('estimated_cost') or '0')) for r in records),
            Decimal('0'),
        )

        budget = self.monthly_budget_usd
        remaining_usd, percent_used, is_over_budget = self._budget_fields(current_spend, budget)
        provider_billed = await self._provider_billed_total(company_id, year, month)
        return BudgetStatus(
            monthly_budget_usd=budget,
            current_spend_usd=current_spend,
            remaining_usd=remaining_usd,
            percent_used=percent_used,
            is_over_budget=is_over_budget,
            reconcile_tolerance_percent=self.reconcile_tolerance_percent,
            reconciliation=build_reconciliation(
                current_spend, provider_billed, self.reconcile_tolerance_percent
            ),
        )

    @staticmethod
    def _budget_fields(
        current_spend: Decimal, budget: Decimal | None
    ) -> tuple[Decimal | None, float | None, bool]:
        if budget is None:
            return None, None, False
        remaining = budget - current_spend
        if budget <= 0:
            return remaining, None, False
        return remaining, float(current_spend / budget * 100), current_spend > budget

    async def _provider_billed_total(
        self, company_id: object, year: int, month: int
    ) -> Decimal | None:
        source = self.provider_bill_source
        if not self.enabled or source is None:
            return None
        raw = await _maybe_await(source.get_billed_total_usd, company_id, year, month)
        if raw is None:
            return None
        try:
            return Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            return None

    async def _fetch_month_records(
        self, company_id: object, year: int, month: int
    ) -> list[dict[str, Any]]:
        """Fetch all metering records for a company and month."""
        if not self.enabled:
            return []

        company = _text(company_id)
        if not company:
            return []

        month_prefix = f'MONTH#{year:04d}-{month:02d}#'
        pk = f'COMPANY#{company}'

        records: list[dict[str, Any]] = []

        if self.table is not None:
            try:
                # Query with pagination
                last_evaluated_key = None
                while True:
                    query_kwargs: dict[str, Any] = {
                        'KeyConditionExpression': 'pk = :pk AND begins_with(sk, :sk)',
                        'ExpressionAttributeValues': {':pk': pk, ':sk': month_prefix},
                    }
                    if last_evaluated_key:
                        query_kwargs['ExclusiveStartKey'] = last_evaluated_key

                    response = await _maybe_await(self.table.query, **query_kwargs)
                    records.extend(response.get('Items', []))

                    last_evaluated_key = response.get('LastEvaluatedKey')
                    if not last_evaluated_key:
                        break
            except Exception as exc:
                _LOGGER.warning(
                    'metering read failed for company=%s month=%s-%s: %s',
                    company,
                    year,
                    month,
                    exc,
                )
                if self.table_injected:
                    return []
        else:
            # Fallback to in-memory
            for (record_pk, _sk), item in self._memory.items():
                if record_pk == pk and str(item.get('sk', '')).startswith(month_prefix):
                    records.append(item)

        return records


# Naming variants
DynamoDBMeteringRead = DynamoMeteringRead
DynamoMeteringReadAdapter = DynamoMeteringRead
MeteringReadAdapter = DynamoMeteringRead

__all__ = [
    'DynamoDBMeteringRead',
    'DynamoMeteringRead',
    'DynamoMeteringReadAdapter',
    'MeteringReadAdapter',
]
