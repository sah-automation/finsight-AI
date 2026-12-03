"""Shared fixtures and a SQL-shape fake for notification preferences tests.

The fake session answers the same SQL shapes as migration 0010's
``notification_preferences_get``/``notification_preference_update`` functions,
so the shared contract runs through the production adapter without a database.
Its field filtering deliberately mirrors migration 0010's SQL; keep the two
aligned when the schema changes.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from finsight.domain.ports.notification_preferences_port import NotificationPreference

if TYPE_CHECKING:
    from collections.abc import Mapping


EVENT_TYPES = ('ingestion_complete', 'job_failed', 'dashboard_stale', 'weekly_digest')
DEFAULT_EMAIL_ENABLED = True
DEFAULT_PUSH_ENABLED = False


def config() -> Any:
    """Build the injected config slices the adapter validates and filters by."""
    return SimpleNamespace(
        notifications=SimpleNamespace(
            event_types=list(EVENT_TYPES),
            default_email_enabled=DEFAULT_EMAIL_ENABLED,
            default_push_enabled=DEFAULT_PUSH_ENABLED,
        ),
    )


def default_preferences() -> list[NotificationPreference]:
    """Return the expected default preferences for all event types."""
    return [
        NotificationPreference(
            event_type=event_type,
            email_enabled=DEFAULT_EMAIL_ENABLED,
            push_enabled=DEFAULT_PUSH_ENABLED,
        )
        for event_type in EVENT_TYPES
    ]


def visible_all() -> list[str]:
    """Return all configured event types."""
    return list(EVENT_TYPES)


class _Result:
    def __init__(self, rows: list[Any] | None = None) -> None:
        self._rows = rows or []

    def fetchall(self) -> list[Any]:
        return self._rows


def _row(
    event_type: str, email_enabled: bool, push_enabled: bool, updated_at: Any
) -> dict[str, Any]:
    return {
        'event_type': event_type,
        'email_enabled': email_enabled,
        'push_enabled': push_enabled,
        'updated_at': updated_at,
    }


class NotificationPreferencesSqlSession:
    """Record statements and emulate migration 0010's notification preferences SQL functions."""

    def __init__(self, config: Any) -> None:
        self._config = config
        self._rows: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.statements: list[tuple[str, dict[str, Any]]] = []
        self.commits = 0

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = str(statement)
        bound = dict(params or {})
        self.statements.append((sql, bound))
        if 'set_config' in sql:
            return _Result()
        if 'notification_preferences_get' in sql:
            return self._get(bound)
        if 'notification_preference_update' in sql:
            return self._update(bound)
        raise AssertionError(f'unexpected SQL: {sql}')

    def _key(self, params: Mapping[str, Any]) -> tuple[str, str, str]:
        return (
            str(params['company_id']),
            str(params['user_id']),
            str(params.get('event_type', '')),
        )

    def _get(self, params: Mapping[str, Any]) -> _Result:
        event_types = json.loads(params['event_types'])
        rows = []
        for event_type in event_types:
            key = (str(params['company_id']), str(params['user_id']), event_type)
            stored = self._rows.get(key)
            if stored is None:
                # Use defaults
                rows.append(_row(event_type, DEFAULT_EMAIL_ENABLED, DEFAULT_PUSH_ENABLED, None))
            else:
                rows.append(
                    _row(
                        event_type,
                        stored['email_enabled'],
                        stored['push_enabled'],
                        stored.get('updated_at'),
                    )
                )
        return _Result(rows)

    def _update(self, params: Mapping[str, Any]) -> _Result:
        key = (str(params['company_id']), str(params['user_id']), str(params['event_type']))
        stored = self._rows.get(key)

        if stored is None:
            # Use defaults
            email_enabled = DEFAULT_EMAIL_ENABLED
            push_enabled = DEFAULT_PUSH_ENABLED
        else:
            email_enabled = stored['email_enabled']
            push_enabled = stored['push_enabled']

        # Apply partial updates
        if params.get('email_enabled') is not None:
            email_enabled = params['email_enabled']
        if params.get('push_enabled') is not None:
            push_enabled = params['push_enabled']

        updated_at = datetime.now(UTC)
        self._rows[key] = {
            'email_enabled': email_enabled,
            'push_enabled': push_enabled,
            'updated_at': updated_at,
        }

        return _Result([_row(params['event_type'], email_enabled, push_enabled, updated_at)])

    def commit(self) -> None:
        self.commits += 1
