"""SQL-only Postgres/Neon notification preferences repository implementing the port.

Reads and updates call the ``notification_preferences_get`` and
``notification_preference_update`` functions from migration 0010 with the
company RLS context set for the transaction.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from finsight.adapters.base import BaseRepository
from finsight.domain.ports.notification_preferences_port import (
    NotificationPreference,
    NotificationPreferencesPort,
)

if TYPE_CHECKING:
    from finsight.core.types import CompanyId, UserId


_GET_SQL = (
    'SELECT * FROM notification_preferences_get(:company_id, :user_id, CAST(:event_types AS jsonb))'
)
_UPDATE_SQL = (
    'SELECT * FROM notification_preference_update('
    ':company_id, :user_id, :event_type, :email_enabled, :push_enabled)'
)


class PostgresNotificationPreferences(NotificationPreferencesPort, BaseRepository):
    """Tenant- and user-scoped notification preferences store backed by the relational table."""

    def __init__(self, config: Any, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._config = config
        # Validate config has notifications section
        if config is None or getattr(config, 'notifications', None) is None:
            raise ValueError('notifications config section is required')

    @property
    def _event_types(self) -> list[str]:
        """Get configured event types from config."""
        return list(getattr(self._config.notifications, 'event_types', []))

    def _row_to_preference(self, row: Any) -> NotificationPreference:
        """Convert a database row to a NotificationPreference.

        Handles:
        - SQLAlchemy Row objects (with _mapping attribute)
        - Plain dictionaries (from test fakes)
        - Plain tuples/lists (fallback)

        The notification_preferences_get function returns:
        event_type, email_enabled, push_enabled, updated_at
        The notification_preference_update function returns:
        out_event_type, email_enabled, push_enabled, updated_at
        """
        # Check for SQLAlchemy Row with _mapping
        mapping = getattr(row, '_mapping', None)
        if mapping is not None:
            values = dict(mapping)
        # Check for dict-like objects (has .get method)
        elif hasattr(row, 'get'):
            values = dict(row)
        else:
            # Fallback to index-based access for plain tuples/lists
            # ruff: noqa: PLR2004 (index constants for row access)
            row_len = len(row)
            values = {
                'event_type': row[0] if row_len > 0 else None,
                'email_enabled': row[1] if row_len > 1 else None,
                'push_enabled': row[2] if row_len > 2 else None,
                'updated_at': row[3] if row_len > 3 else None,
            }

        # Handle both 'event_type' (from get) and 'out_event_type' (from update)
        event_type = values.get('event_type') or values.get('out_event_type')
        return NotificationPreference(
            event_type=event_type or '',
            email_enabled=values.get('email_enabled', True),
            push_enabled=values.get('push_enabled', False),
        )

    async def _set_tenant(self, tenant: str) -> None:
        await self._raw_execute(
            "SELECT set_config('app.company_id', :company_id, true)",
            {'company_id': tenant},
        )

    async def _clear_tenant(self) -> None:
        await self._raw_execute("SELECT set_config('app.company_id', CAST(NULL AS text), true)")
        self._rls_company_id = None

    @asynccontextmanager
    async def _tenant_scope(self, company_id: Any) -> Any:
        await self._set_tenant(str(company_id))
        try:
            yield
        finally:
            await self._clear_tenant()

    async def get_preferences(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> list[NotificationPreference]:
        """Return all notification preferences for the user."""
        event_types_json = json.dumps(self._event_types)
        async with self._tenant_scope(company_id):
            result = await self._raw_execute(
                _GET_SQL,
                {
                    'company_id': str(company_id),
                    'user_id': str(user_id),
                    'event_types': event_types_json,
                },
            )
            rows = await self._fetchall(result)
            return [self._row_to_preference(row) for row in rows]

    async def update_preference(
        self,
        company_id: CompanyId,
        user_id: UserId,
        event_type: str,
        *,
        email_enabled: bool | None = None,
        push_enabled: bool | None = None,
    ) -> NotificationPreference:
        """Update a single notification preference."""
        if event_type not in self._event_types:
            raise ValueError(f'Unknown event_type: {event_type}. Configured: {self._event_types}')

        async with self._tenant_scope(company_id):
            result = await self._raw_execute(
                _UPDATE_SQL,
                {
                    'company_id': str(company_id),
                    'user_id': str(user_id),
                    'event_type': event_type,
                    'email_enabled': email_enabled,
                    'push_enabled': push_enabled,
                },
            )
            rows = await self._fetchall(result)
            if not rows:
                raise RuntimeError(f'Failed to update preference for {event_type}')
            return self._row_to_preference(rows[0])
