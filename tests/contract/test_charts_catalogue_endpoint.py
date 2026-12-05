"""Contract tests for the ``GET /charts`` catalogue endpoint (issue #408)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.core.config import reset_config
from finsight.entrypoints.api import charts
from finsight.entrypoints.api.api_principal import ApiPrincipal

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
INVOICE_VERSION = '10000000-0000-4000-8000-000000000001'
BOARD_VERSION = '10000000-0000-4000-8000-000000000002'

HEADERS = {'x-company-id': COMPANY, 'x-role': 'corporate_finance_planners'}


class _KpiRepository:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    async def get_current(
        self, company_id: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        filters = filters or {}
        codes = filters.get('kpi_codes')
        rows = (
            self.rows if not codes else [row for row in self.rows if row.get('kpi_code') in codes]
        )
        return [dict(row) for row in rows]


class _DocumentRepository:
    def __init__(self, versions: list[Any]) -> None:
        self.versions = versions

    async def list_document_versions(self, company_id: str, **kwargs: Any) -> list[Any]:
        return list(self.versions)


def _version(version_id: str, category: str) -> SimpleNamespace:
    return SimpleNamespace(document_version_id=version_id, category=category, state='committed')


def _row(kpi_code: str = 'revenue', version: str = INVOICE_VERSION) -> dict[str, Any]:
    return {
        'kpi_code': kpi_code,
        'period': '2025-Q1',
        'document_version_id': version,
        'source_citations': [f'cit:v1:{version}:p1'],
    }


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    kpi_repository = _KpiRepository([_row('revenue'), _row('burn_rate', BOARD_VERSION)])
    document_repository = _DocumentRepository(
        [_version(INVOICE_VERSION, 'invoice'), _version(BOARD_VERSION, 'board_report')]
    )
    container = SimpleNamespace(
        kpi_repository=kpi_repository, document_repository=document_repository
    )
    monkeypatch.setattr(charts, 'get_container', lambda: container)
    app = FastAPI()
    app.include_router(charts.router)
    with TestClient(app) as client:
        yield client, app
    reset_config()


def test_catalogue_returns_contract_envelope(api: Any) -> None:
    client, _ = api
    response = client.get('/charts', headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'contract_version', 'items'}
    assert body['contract_version'] == 1
    assert isinstance(body['items'], list)


def test_hidden_kpi_is_dropped(api: Any) -> None:
    client, app = api
    principal = ApiPrincipal(
        company_id=COMPANY,
        user_id='user-1',
        role_id='corporate_finance_planners',
        access_scope=('invoice',),
        role_actions=('kpi_view',),
        category_permissions={'invoice': ('read',)},
    )
    app.dependency_overrides[charts.kpi_view_dependency] = lambda: principal
    response = client.get('/charts', headers=HEADERS)
    assert response.status_code == 200
    ids = [item['chart_id'] for item in response.json()['items']]
    assert 'revenue_trend' in ids
    assert 'burn_comparison' not in ids


def test_empty_catalogue_is_normal_200(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    kpi_repository = _KpiRepository([])
    document_repository = _DocumentRepository([_version(INVOICE_VERSION, 'invoice')])
    container = SimpleNamespace(
        kpi_repository=kpi_repository, document_repository=document_repository
    )
    monkeypatch.setattr(charts, 'get_container', lambda: container)
    app = FastAPI()
    app.include_router(charts.router)
    client = TestClient(app)
    response = client.get('/charts', headers=HEADERS)
    assert response.status_code == 200
    assert response.json()['items'] == []
    reset_config()


@pytest.mark.parametrize(
    'role', ['executive_leadership', 'corporate_finance_planners', 'audit_compliance']
)
def test_roles_with_kpi_view_can_read_catalogue(api: Any, role: str) -> None:
    client, _ = api
    response = client.get('/charts', headers={'x-company-id': COMPANY, 'x-role': role})
    assert response.status_code == 200


def test_company_admin_is_denied(api: Any) -> None:
    client, _ = api
    response = client.get('/charts', headers={'x-company-id': COMPANY, 'x-role': 'company_admin'})
    assert response.status_code == 403


def test_budget_variance_omitted_when_budget_hidden(api: Any) -> None:
    client, app = api
    principal = ApiPrincipal(
        company_id=COMPANY,
        user_id='user-1',
        role_id='corporate_finance_planners',
        access_scope=('invoice',),
        role_actions=('kpi_view',),
        category_permissions={'invoice': ('read',)},
    )
    app.dependency_overrides[charts.kpi_view_dependency] = lambda: principal
    response = client.get('/charts', headers=HEADERS)
    assert response.status_code == 200
    ids = [item['chart_id'] for item in response.json()['items']]
    assert 'budget_variance' not in ids
