"""Contract tests for the ``GET /cost/*`` endpoints (issue #407)."""

from __future__ import annotations

import calendar
import json
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.core.config import reset_config
from finsight.entrypoints.api import cost
from finsight.entrypoints.api.app import create_app

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'

HEADERS_EXECUTIVE = {'x-company-id': COMPANY, 'x-role': 'executive_leadership'}
HEADERS_SYSTEM_ADMIN = {'x-company-id': COMPANY, 'x-role': 'system_admin'}
HEADERS_FINANCE = {'x-company-id': COMPANY, 'x-role': 'corporate_finance_planners'}
HEADERS_AUDIT = {'x-company-id': COMPANY, 'x-role': 'audit_compliance'}


class _MeteringReadRepository:
    def __init__(self, records: list[dict[str, Any]]) -> None:
        self.records = records
        self.company_id: str | None = None
        self.year: int | None = None
        self.month: int | None = None
        self.calls: dict[str, int] = {}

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
        return SimpleNamespace(
            total_usd=total,
            budget_usd=Decimal('1000.00'),
            budget_used_pct=float(total / Decimal('1000.00') * 100) if total > 0 else 0.0,
            currency='USD',
        )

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
    }
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    assert body['total_usd'] == '100.00'
    assert body['budget_usd'] == '1000.00'
    assert body['budget_used_pct'] == 10.0
    assert body['currency'] == 'USD'
    assert repo.company_id == COMPANY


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
    }
    assert body['contract_version'] == 1
    assert body['month'] == '2026-11'
    assert body['monthly_budget_usd'] == '1000.00'
    assert body['current_spend_usd'] == '100.00'
    assert body['remaining_usd'] == '900.00'
    assert body['percent_used'] == 10.0
    assert body['is_over_budget'] is False


def test_missing_month_param_returns_422(api: Any) -> None:
    client, _, _ = api

    response = client.get('/cost/summary', headers=HEADERS_EXECUTIVE)

    assert response.status_code == 422


def test_invalid_month_format_returns_422(api: Any) -> None:
    client, _, _ = api

    response = client.get('/cost/summary', params={'month': '2026-13'}, headers=HEADERS_EXECUTIVE)
    assert response.status_code == 422

    response = client.get('/cost/summary', params={'month': '26-11'}, headers=HEADERS_EXECUTIVE)
    assert response.status_code == 422

    response = client.get(
        '/cost/summary', params={'month': 'november-2026'}, headers=HEADERS_EXECUTIVE
    )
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


def test_system_admin_gets_200(api: Any) -> None:
    client, _, _repo = api

    for endpoint in (
        '/cost/summary',
        '/cost/by-service',
        '/cost/by-model',
        '/cost/daily',
        '/cost/budget',
    ):
        response = client.get(endpoint, params={'month': '2026-11'}, headers=HEADERS_SYSTEM_ADMIN)
        assert response.status_code == 200, f'{endpoint} failed for system_admin'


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


def test_openapi_schema_publishes_cost_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    schema = create_app().openapi()

    for endpoint in (
        '/cost/summary',
        '/cost/by-service',
        '/cost/by-model',
        '/cost/daily',
        '/cost/budget',
    ):
        assert endpoint in schema['paths']
        operation = schema['paths'][endpoint]['get']
        assert operation['operationId'].startswith('get_cost_')
        parameters = {p['name']: p for p in operation['parameters']}
        assert 'month' in parameters
        assert parameters['month']['required'] is True
        assert parameters['month']['schema']['pattern'] == '^\\d{4}-\\d{2}$'

    reset_config()
