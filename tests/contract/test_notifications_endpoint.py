"""Contract tests for the notifications API endpoints (GET/PUT /notifications)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.core.config import reset_config
from finsight.domain.ports.notification_preferences_port import (
    NotificationPreference,
)
from finsight.entrypoints.api import notifications
from finsight.entrypoints.api.app import create_app

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
USER = '8e1a0000-0000-4000-8000-000000000001'
HEADERS = {'x-company-id': COMPANY, 'x-user-id': USER, 'x-role': 'corporate_finance_planners'}


class _NotificationPreferencesRepository:
    """Fake notification preferences store for testing."""

    def __init__(self, preferences: dict[str, NotificationPreference] | None = None) -> None:
        self._prefs = preferences or {}

    async def get_preferences(
        self, company_id: Any, user_id: Any, *, visible_ids: Any = None
    ) -> list[NotificationPreference]:
        # Return all configured event types with stored or default values
        event_types = ['ingestion_complete', 'job_failed', 'dashboard_stale', 'weekly_digest']
        result = []
        for event_type in event_types:
            key = (str(company_id), str(user_id), event_type)
            if key in self._prefs:
                result.append(self._prefs[key])
            else:
                result.append(
                    NotificationPreference(
                        event_type=event_type,
                        email_enabled=True,
                        push_enabled=False,
                    )
                )
        return result

    async def update_preference(
        self,
        company_id: Any,
        user_id: Any,
        event_type: str,
        *,
        email_enabled: bool | None = None,
        push_enabled: bool | None = None,
    ) -> NotificationPreference:
        key = (str(company_id), str(user_id), event_type)
        current = self._prefs.get(key)
        if current is None:
            email = True
            push = False
        else:
            email = current.email_enabled
            push = current.push_enabled

        if email_enabled is not None:
            email = email_enabled
        if push_enabled is not None:
            push = push_enabled

        updated = NotificationPreference(
            event_type=event_type,
            email_enabled=email,
            push_enabled=push,
        )
        self._prefs[key] = updated
        return updated


def _client(
    monkeypatch: pytest.MonkeyPatch, repository: _NotificationPreferencesRepository
) -> TestClient:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    container = SimpleNamespace(notification_preferences_repository=repository)
    monkeypatch.setattr(notifications, 'get_container', lambda: container)
    app = FastAPI()
    app.include_router(notifications.router)
    return TestClient(app)


def test_get_notifications_returns_all_event_types_with_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    response = client.get('/notifications', headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body['contract_version'] == 1
    assert len(body['items']) == 4
    event_types = {item['event_type'] for item in body['items']}
    assert event_types == {'ingestion_complete', 'job_failed', 'dashboard_stale', 'weekly_digest'}
    for item in body['items']:
        assert item['email_enabled'] is True
        assert item['push_enabled'] is False
    reset_config()


def test_get_notifications_returns_stored_values(monkeypatch: pytest.MonkeyPatch) -> None:
    # Pre-populate with custom values
    repo = _NotificationPreferencesRepository(
        {
            (
                '7e1a0000-0000-4000-8000-000000000001',
                '8e1a0000-0000-4000-8000-000000000001',
                'ingestion_complete',
            ): NotificationPreference(
                event_type='ingestion_complete', email_enabled=False, push_enabled=True
            ),
        }
    )
    client = _client(monkeypatch, repo)

    response = client.get('/notifications', headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    ingestion = next(item for item in body['items'] if item['event_type'] == 'ingestion_complete')
    assert ingestion['email_enabled'] is False
    assert ingestion['push_enabled'] is True
    # Others should have defaults
    job_failed = next(item for item in body['items'] if item['event_type'] == 'job_failed')
    assert job_failed['email_enabled'] is True
    assert job_failed['push_enabled'] is False
    reset_config()


def test_put_notifications_updates_single_preference(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    # Update email for ingestion_complete
    response = client.put(
        '/notifications',
        json={'event_type': 'ingestion_complete', 'email_enabled': False},
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    ingestion = next(item for item in body['items'] if item['event_type'] == 'ingestion_complete')
    assert ingestion['email_enabled'] is False
    assert ingestion['push_enabled'] is False  # Unchanged
    reset_config()


def test_put_notifications_updates_push_only(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    # Update push for job_failed
    response = client.put(
        '/notifications',
        json={'event_type': 'job_failed', 'push_enabled': True},
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    job_failed = next(item for item in body['items'] if item['event_type'] == 'job_failed')
    assert job_failed['email_enabled'] is True  # Unchanged
    assert job_failed['push_enabled'] is True
    reset_config()


def test_put_notifications_updates_both(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    # Update both for dashboard_stale
    response = client.put(
        '/notifications',
        json={'event_type': 'dashboard_stale', 'email_enabled': False, 'push_enabled': True},
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    dashboard = next(item for item in body['items'] if item['event_type'] == 'dashboard_stale')
    assert dashboard['email_enabled'] is False
    assert dashboard['push_enabled'] is True
    reset_config()


def test_put_notifications_unknown_event_type_returns_422(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    response = client.put(
        '/notifications',
        json={'event_type': 'unknown_event', 'email_enabled': True},
        headers=HEADERS,
    )

    assert response.status_code == 422
    body = response.json()
    assert 'Unknown event_type' in body['detail']
    reset_config()


def test_put_notifications_missing_event_type_returns_422(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    response = client.put(
        '/notifications',
        json={'email_enabled': True},  # Missing event_type
        headers=HEADERS,
    )

    assert response.status_code == 422
    reset_config()


def test_get_notifications_unauthorized_returns_403(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    # No headers
    response = client.get('/notifications')

    assert response.status_code == 403
    reset_config()


def test_put_notifications_unauthorized_returns_403(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _NotificationPreferencesRepository())

    response = client.put(
        '/notifications',
        json={'event_type': 'ingestion_complete', 'email_enabled': True},
    )

    assert response.status_code == 403
    reset_config()


def test_published_openapi_schema_matches_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    schema = create_app().openapi()

    # Check GET /notifications
    get_op = schema['paths']['/notifications']['get']
    assert get_op['operationId'] == 'get_notification_preferences'
    assert '200' in get_op['responses']
    get_200 = get_op['responses']['200']['content']['application/json']['schema']
    assert get_200['$ref'] == '#/components/schemas/NotificationPreferencesResponse'

    # Check PUT /notifications
    put_op = schema['paths']['/notifications']['put']
    assert put_op['operationId'] == 'update_notification_preference'
    assert '200' in put_op['responses']
    assert '422' in put_op['responses']
    put_200 = put_op['responses']['200']['content']['application/json']['schema']
    assert put_200['$ref'] == '#/components/schemas/NotificationPreferencesResponse'

    # Check request body
    put_body = put_op['requestBody']['content']['application/json']['schema']
    assert put_body['$ref'] == '#/components/schemas/NotificationPreferencesRequest'

    # Check schemas exist
    assert 'NotificationPreferencesResponse' in schema['components']['schemas']
    assert 'NotificationPreferencesRequest' in schema['components']['schemas']
    assert 'NotificationPreferenceItem' in schema['components']['schemas']

    reset_config()
