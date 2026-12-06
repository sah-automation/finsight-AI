"""Contract tests for the ``GET /audit-logs`` endpoint (issue #406)."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.core.config import reset_config
from finsight.core.config.loader import ConfigError
from finsight.entrypoints.api import audit_log
from finsight.entrypoints.api.app import create_app

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
OTHER_COMPANY = '7e1a0000-0000-4000-8000-000000000002'
ACTOR_1 = str(uuid4())
ACTOR_2 = str(uuid4())

HEADERS_AUDIT_COMPLIANCE = {'x-company-id': COMPANY, 'x-role': 'audit_compliance'}
HEADERS_COMPANY_ADMIN = {'x-company-id': COMPANY, 'x-role': 'company_admin'}
HEADERS_EXECUTIVE = {'x-company-id': COMPANY, 'x-role': 'executive_leadership'}
HEADERS_FINANCE = {'x-company-id': COMPANY, 'x-role': 'corporate_finance_planners'}
HEADERS_OTHER_AUDIT = {'x-company-id': OTHER_COMPANY, 'x-role': 'audit_compliance'}


def _decode_cursor(cursor: str) -> tuple[str, str]:
    """Decode cursor into created_at string and id string."""
    padding = '=' * (-len(cursor) % 4)
    payload = json.loads(base64.urlsafe_b64decode(cursor + padding).decode('utf-8'))
    return payload['created_at'], payload['id']


def _encode_cursor(created_at: str, entry_id: str) -> str:
    """Encode cursor as base64 JSON of created_at and id."""
    payload = json.dumps(
        {'created_at': created_at, 'id': entry_id},
        separators=(',', ':'),
    ).encode('utf-8')
    return base64.urlsafe_b64encode(payload).rstrip(b'=').decode('ascii')


class _AuditLogRepository:
    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries
        self.company_id: str | None = None
        self.filters: dict[str, Any] | None = None
        self.calls = 0

    async def list_entries(
        self,
        company_id: Any,
        *,
        action: list[str] | None = None,
        actor_id: Any | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        from_ts: Any | None = None,
        to_ts: Any | None = None,
        query: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> Any:
        self.company_id = str(company_id)
        self.filters = {
            'action': action,
            'actor_id': str(actor_id) if actor_id else None,
            'resource_type': resource_type,
            'resource_id': resource_id,
            'from_ts': from_ts,
            'to_ts': to_ts,
            'query': query,
            'limit': limit,
            'cursor': cursor,
        }
        self.calls += 1

        # Default limit if not provided
        effective_limit = limit if limit is not None else 50

        # Simple in-memory filtering for tests
        filtered = [e for e in self.entries if str(e.get('company_id')) == str(company_id)]

        if action:
            filtered = [e for e in filtered if e.get('action') in action]
        if actor_id:
            filtered = [e for e in filtered if str(e.get('actor_id') or '') == str(actor_id)]
        if resource_type:
            filtered = [e for e in filtered if e.get('resource_type') == resource_type]
        if resource_id:
            filtered = [e for e in filtered if str(e.get('resource_id') or '') == resource_id]
        if from_ts:
            filtered = [e for e in filtered if e.get('created_at').isoformat() >= from_ts]
        if to_ts:
            filtered = [e for e in filtered if e.get('created_at').isoformat() <= to_ts]
        if query:
            needle = query.casefold()
            filtered = [
                e
                for e in filtered
                if needle
                in ' '.join(
                    str(e.get(field) or '')
                    for field in (
                        'actor_display_name',
                        'resource_display_text',
                        'detail_display_text',
                    )
                ).casefold()
            ]

        # Sort by created_at DESC, id DESC
        filtered.sort(
            key=lambda e: (e.get('created_at').isoformat(), str(e.get('id'))), reverse=True
        )

        # Cursor pagination
        if cursor:
            try:
                cursor_created_at, cursor_id = _decode_cursor(cursor)
                filtered = [
                    e
                    for e in filtered
                    if e.get('created_at').isoformat() < cursor_created_at
                    or (
                        e.get('created_at').isoformat() == cursor_created_at
                        and str(e.get('id')) < cursor_id
                    )
                ]
            except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError('Invalid cursor.') from exc

        page = filtered[: effective_limit + 1]
        next_cursor = None
        if len(page) > effective_limit:
            page = page[:effective_limit]
            last = page[-1]
            next_cursor = _encode_cursor(last.get('created_at').isoformat(), str(last.get('id')))

        # Convert to SimpleNamespace for attribute access
        items = []
        for e in page:
            item = SimpleNamespace(**e)
            items.append(item)

        return SimpleNamespace(items=items, next_cursor=next_cursor)

    async def list_actions(self, company_id: Any) -> list[str]:
        """List distinct actions available to one company."""
        return sorted(
            {
                str(e.get('action'))
                for e in self.entries
                if str(e.get('company_id')) == str(company_id)
            }
        )


def _make_entry(
    *,
    entry_id: str | None = None,
    company_id: str = COMPANY,
    actor_id: str | None = None,
    action: str = 'document.uploaded',
    resource_type: str = 'document',
    resource_id: str | None = None,
    detail: dict | None = None,
    created_at: datetime | None = None,
    actor_display_name: str | None = None,
    resource_display_text: str | None = None,
    detail_display_text: str | None = None,
) -> dict[str, Any]:
    return {
        'id': entry_id or str(uuid4()),
        'company_id': company_id,
        'actor_id': actor_id,
        'action': action,
        'resource_type': resource_type,
        'resource_id': resource_id,
        'detail': detail or {},
        'created_at': created_at or datetime.now(UTC),
        'actor_display_name': actor_display_name,
        'resource_display_text': resource_display_text,
        'detail_display_text': detail_display_text,
    }


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    # Add audit_log config for the paginator
    audit_log_config = SimpleNamespace(page_size_default=50, page_size_max=100)
    # Create a mock config with all required attributes
    mock_config = SimpleNamespace(audit_log=audit_log_config)

    # Patch the functions in the audit_log module where they are used
    def patched_load_config(*args: object, **kwargs: object) -> SimpleNamespace:
        return mock_config

    monkeypatch.setattr(audit_log, 'load_config', patched_load_config)
    monkeypatch.setattr(audit_log, 'get_config', patched_load_config)

    # Create test entries
    entries = [
        _make_entry(
            entry_id='11111111-1111-1111-1111-111111111111',
            action='document.uploaded',
            resource_type='document',
            actor_id=ACTOR_1,
            created_at=datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC),
        ),
        _make_entry(
            entry_id='22222222-2222-2222-2222-222222222222',
            action='user.invited',
            resource_type='user',
            actor_id=ACTOR_2,
            created_at=datetime(2025, 6, 2, 12, 0, 0, tzinfo=UTC),
        ),
        _make_entry(
            entry_id='33333333-3333-3333-3333-333333333333',
            action='document.deleted',
            resource_type='document',
            actor_id=ACTOR_1,
            created_at=datetime(2025, 6, 3, 12, 0, 0, tzinfo=UTC),
        ),
        _make_entry(
            entry_id='44444444-4444-4444-4444-444444444444',
            action='layout.updated',
            resource_type='layout',
            actor_id=ACTOR_1,
            created_at=datetime(2025, 6, 4, 12, 0, 0, tzinfo=UTC),
        ),
        _make_entry(
            entry_id='55555555-5555-5555-5555-555555555555',
            action='user.role_changed',
            resource_type='user',
            actor_id=ACTOR_2,
            created_at=datetime(2025, 6, 5, 12, 0, 0, tzinfo=UTC),
        ),
    ]

    audit_log_repository = _AuditLogRepository(entries)
    container = SimpleNamespace(audit_log_read=audit_log_repository)

    def _get_container_stub(*args: object, **kwargs: object) -> SimpleNamespace:
        return container

    monkeypatch.setattr(audit_log, 'get_container', _get_container_stub)

    app = FastAPI()
    app.include_router(audit_log.router)
    with TestClient(app) as client:
        yield client, app, audit_log_repository
    reset_config()


def test_list_audit_logs_returns_contract_envelope_and_cursor_page(api: Any) -> None:
    client, _, repo = api

    response = client.get('/audit-logs', params={'limit': 2}, headers=HEADERS_AUDIT_COMPLIANCE)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {'contract_version', 'items', 'next_cursor'}
    assert body['contract_version'] == 1
    assert len(body['items']) == 2
    assert body['items'][0]['action'] == 'user.role_changed'  # Latest first
    assert body['items'][1]['action'] == 'layout.updated'
    assert isinstance(body['next_cursor'], str) and body['next_cursor']
    assert repo.company_id == COMPANY


def test_list_audit_logs_uses_cursor_for_next_page(api: Any) -> None:
    client, _, _ = api

    first = client.get('/audit-logs', params={'limit': 2}, headers=HEADERS_AUDIT_COMPLIANCE).json()
    second = client.get(
        '/audit-logs',
        params={'limit': 2, 'cursor': first['next_cursor']},
        headers=HEADERS_AUDIT_COMPLIANCE,
    )

    assert second.status_code == 200
    body = second.json()
    assert len(body['items']) == 2
    assert body['items'][0]['action'] == 'document.deleted'
    assert body['items'][1]['action'] == 'user.invited'
    assert body['next_cursor'] is not None

    # Third page
    third = client.get(
        '/audit-logs',
        params={'limit': 2, 'cursor': body['next_cursor']},
        headers=HEADERS_AUDIT_COMPLIANCE,
    )
    assert third.status_code == 200
    assert len(third.json()['items']) == 1
    assert third.json()['next_cursor'] is None


def test_action_filter_single(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/audit-logs', params={'action': 'document.uploaded'}, headers=HEADERS_AUDIT_COMPLIANCE
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body['items']) == 1
    assert body['items'][0]['action'] == 'document.uploaded'
    assert repo.filters['action'] == ['document.uploaded']


def test_action_filter_multiple(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/audit-logs',
        params={'action': ['document.uploaded', 'document.deleted']},
        headers=HEADERS_AUDIT_COMPLIANCE,
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body['items']) == 2
    actions = {item['action'] for item in body['items']}
    assert actions == {'document.uploaded', 'document.deleted'}
    assert repo.filters['action'] == ['document.uploaded', 'document.deleted']


def test_actor_id_filter(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/audit-logs', params={'actor_id': ACTOR_1}, headers=HEADERS_AUDIT_COMPLIANCE
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body['items']) == 3
    assert all(item['actor_id'] == ACTOR_1 for item in body['items'])
    assert repo.filters['actor_id'] == ACTOR_1


def test_resource_type_filter(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/audit-logs', params={'resource_type': 'document'}, headers=HEADERS_AUDIT_COMPLIANCE
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body['items']) == 2
    assert all(item['resource_type'] == 'document' for item in body['items'])
    assert repo.filters['resource_type'] == 'document'


def test_date_range_filter(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/audit-logs',
        params={'from_date': '2025-06-02', 'to_date': '2025-06-04'},
        headers=HEADERS_AUDIT_COMPLIANCE,
    )

    assert response.status_code == 200
    body = response.json()
    assert len(body['items']) == 3
    assert repo.filters['from_ts'] == '2025-06-02T00:00:00Z'
    assert repo.filters['to_ts'] == '2025-06-04T23:59:59Z'


def test_combined_filters_query_and_limit_are_sent_to_the_repository(api: Any) -> None:
    client, _, repo = api

    response = client.get(
        '/audit-logs',
        params={
            'action': ['document.uploaded', 'document.deleted'],
            'actor_id': ACTOR_1,
            'resource_type': 'document',
            'resource_id': 'doc-1',
            'from_date': '2025-06-01',
            'to_date': '2025-06-30',
            'query': 'Q3 Report',
            'limit': 25,
        },
        headers=HEADERS_AUDIT_COMPLIANCE,
    )

    assert response.status_code == 200
    assert repo.filters == {
        'action': ['document.uploaded', 'document.deleted'],
        'actor_id': ACTOR_1,
        'resource_type': 'document',
        'resource_id': 'doc-1',
        'from_ts': '2025-06-01T00:00:00Z',
        'to_ts': '2025-06-30T23:59:59Z',
        'query': 'Q3 Report',
        'limit': 25,
        'cursor': None,
    }


def test_list_audit_logs_returns_display_fields_with_non_leaking_fallback(api: Any) -> None:
    client, _, repo = api
    repo.entries[:] = [
        _make_entry(
            entry_id='11111111-1111-1111-1111-111111111111',
            action='document.uploaded',
            created_at=datetime(2025, 6, 2, tzinfo=UTC),
            actor_display_name='Priya Nair',
            resource_display_text='Q3 Report',
            detail_display_text='Uploaded version 2 (48 pages)',
        ),
        _make_entry(
            entry_id='22222222-2222-2222-2222-222222222222',
            action='layout.updated',
            actor_id=ACTOR_2,
            created_at=datetime(2025, 6, 1, tzinfo=UTC),
        ),
    ]

    response = client.get('/audit-logs', headers=HEADERS_AUDIT_COMPLIANCE)

    assert response.status_code == 200
    items = {item['action']: item for item in response.json()['items']}
    assert items['document.uploaded']['actor_display_name'] == 'Priya Nair'
    assert items['document.uploaded']['resource_display_text'] == 'Q3 Report'
    assert items['document.uploaded']['detail_display_text'] == ('Uploaded version 2 (48 pages)')
    assert items['layout.updated']['actor_display_name'] == f'User {ACTOR_2}'
    assert items['layout.updated']['resource_display_text'] == 'document'
    assert items['layout.updated']['detail_display_text'] == 'No detail recorded.'


def test_action_values_endpoint_is_company_scoped_and_sorted(api: Any) -> None:
    client, _, repo = api
    repo.entries.append(_make_entry(company_id=OTHER_COMPANY, action='secret.action'))

    response = client.get('/audit-logs/actions', headers=HEADERS_AUDIT_COMPLIANCE)

    assert response.status_code == 200
    assert response.json() == {
        'contract_version': 1,
        'actions': [
            'document.deleted',
            'document.uploaded',
            'layout.updated',
            'user.invited',
            'user.role_changed',
        ],
    }
    assert repo.calls == 0

    other = client.get('/audit-logs/actions', headers=HEADERS_OTHER_AUDIT)
    assert other.status_code == 200
    assert other.json() == {'contract_version': 1, 'actions': ['secret.action']}


def test_action_values_endpoint_denies_unauthorised_role(api: Any) -> None:
    client, _, repo = api

    response = client.get('/audit-logs/actions', headers=HEADERS_FINANCE)

    assert response.status_code == 403
    assert repo.calls == 0


def test_audit_compliance_role_gets_200(api: Any) -> None:
    client, _, _ = api

    response = client.get('/audit-logs', headers=HEADERS_AUDIT_COMPLIANCE)

    assert response.status_code == 200


def test_company_admin_role_gets_200(api: Any) -> None:
    client, _, _ = api

    response = client.get('/audit-logs', headers=HEADERS_COMPANY_ADMIN)

    assert response.status_code == 200


def test_executive_leadership_returns_403(api: Any) -> None:
    client, _, repo = api

    response = client.get('/audit-logs', headers=HEADERS_EXECUTIVE)

    assert response.status_code == 403
    assert repo.calls == 0


def test_corporate_finance_planners_returns_403(api: Any) -> None:
    client, _, repo = api

    response = client.get('/audit-logs', headers=HEADERS_FINANCE)

    assert response.status_code == 403
    assert repo.calls == 0


def test_unknown_cursor_returns_bad_request(api: Any) -> None:
    client, _, _ = api

    response = client.get(
        '/audit-logs', params={'cursor': 'not-a-valid-cursor'}, headers=HEADERS_AUDIT_COMPLIANCE
    )

    assert response.status_code == 400


def test_limit_validation_1_to_100(api: Any) -> None:
    client, _, _ = api

    response = client.get('/audit-logs', params={'limit': 0}, headers=HEADERS_AUDIT_COMPLIANCE)
    assert response.status_code == 422  # Pydantic validation error

    response = client.get('/audit-logs', params={'limit': 101}, headers=HEADERS_AUDIT_COMPLIANCE)
    assert response.status_code == 422


def test_missing_audit_log_config_returns_friendly_server_error(
    api: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, repo = api

    def raise_config_error(*_args: Any, **_kwargs: Any) -> Any:
        raise ConfigError('configuration unavailable')

    monkeypatch.setattr(audit_log, 'get_config', raise_config_error, raising=False)
    monkeypatch.setattr(audit_log, 'load_config', raise_config_error, raising=False)

    response = client.get('/audit-logs', headers=HEADERS_AUDIT_COMPLIANCE)

    assert response.status_code == 500
    assert response.json() == {'detail': 'Service configuration is unavailable.'}
    assert repo.calls == 0


def test_missing_repository_returns_friendly_server_error(
    api: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _, _ = api
    monkeypatch.setattr(audit_log, 'get_container', SimpleNamespace)

    response = client.get('/audit-logs', headers=HEADERS_AUDIT_COMPLIANCE)

    assert response.status_code == 500
    assert response.json() == {'detail': 'Audit log data is temporarily unavailable.'}


def test_openapi_limit_bounds_follow_config() -> None:
    app = FastAPI()
    app.include_router(audit_log.router)
    config = SimpleNamespace(audit_log=SimpleNamespace(page_size_default=25, page_size_max=75))
    audit_log._install_audit_log_openapi_schema(app, config)

    parameters = app.openapi()['paths']['/audit-logs']['get']['parameters']
    limit_schema = next(
        parameter['schema'] for parameter in parameters if parameter['name'] == 'limit'
    )

    assert limit_schema['minimum'] == 1
    assert limit_schema['maximum'] == 75
    assert limit_schema['default'] == 25


def test_openapi_schema_publishes_audit_log_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    schema = create_app().openapi()
    operation = schema['paths']['/audit-logs']['get']
    parameters = {parameter['name']: parameter for parameter in operation['parameters']}

    assert operation['operationId'] == 'list_audit_logs'
    assert 'action' in parameters
    assert 'actor_id' in parameters
    assert 'resource_type' in parameters
    assert 'resource_id' in parameters
    assert 'from_date' in parameters
    assert 'to_date' in parameters
    assert 'query' in parameters
    assert 'limit' in parameters
    assert 'cursor' in parameters

    actions_operation = schema['paths']['/audit-logs/actions']['get']
    assert actions_operation['operationId'] == 'list_audit_log_actions'

    response_schema = operation['responses']['200']['content']['application/json']['schema']
    assert response_schema == {'$ref': '#/components/schemas/AuditLogPageResponse'}
    list_schema = schema['components']['schemas']['AuditLogPageResponse']
    assert set(list_schema['required']) == {'contract_version', 'items', 'next_cursor'}
    assert list_schema['properties']['contract_version']['enum'] == [1]

    entry_schema = schema['components']['schemas']['AuditLogEntryResponse']
    assert 'id' in entry_schema['properties']
    assert 'actor_id' in entry_schema['properties']
    assert 'action' in entry_schema['properties']
    assert 'resource_type' in entry_schema['properties']
    assert 'resource_id' in entry_schema['properties']
    assert 'detail' in entry_schema['properties']
    assert 'created_at' in entry_schema['properties']
    assert 'actor_display_name' in entry_schema['properties']
    assert 'resource_display_text' in entry_schema['properties']
    assert 'detail_display_text' in entry_schema['properties']

    reset_config()
