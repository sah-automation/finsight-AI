"""Value object representing a single audit log entry."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime


def actor_display_fallback(actor_id: Any) -> str:
    """Return an approved identifier-only display value for historical rows."""
    return f'User {actor_id}' if actor_id else 'Unknown user'


def resource_display_fallback(resource_type: Any) -> str:
    """Return a non-leaking resource display value for historical rows."""
    return str(resource_type) if resource_type else 'Unknown resource'


def detail_display_fallback() -> str:
    """Return the approved copy when no display detail was captured."""
    return 'No detail recorded.'


@dataclass(frozen=True, slots=True)
class AuditLogEntry:
    """Immutable audit log entry.

    Attributes:
        id: Unique identifier for the audit log entry.
        company_id: Company identifier for multi-tenancy isolation.
        actor_id: User ID of the actor who performed the action (nullable).
        action: The action type (e.g., "document.uploaded", "user.invited").
        resource_type: The type of resource affected (e.g., "document", "user", "layout").
        resource_id: The specific resource identifier (nullable).
        detail: Additional structured details as JSON.
        created_at: Timestamp when the audit entry was created.
        actor_display_name: Human-readable actor captured when the row was written.
        resource_display_text: Human-readable resource captured when the row was written.
        detail_display_text: Human-readable detail captured when the row was written.
    """

    id: uuid.UUID
    company_id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    detail: dict[str, Any]
    created_at: datetime
    actor_display_name: str = 'Unknown user'
    resource_display_text: str = 'Unknown resource'
    detail_display_text: str = 'No detail recorded.'

    @staticmethod
    def _display_value(row: dict[str, Any], key: str) -> str | None:
        """Read a display value from a row or its persisted detail payload."""
        value = row.get(key)
        if value is None and isinstance(row.get('detail'), dict):
            value = row['detail'].get(key)
        return str(value) if value else None

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> AuditLogEntry:
        """Create an AuditLogEntry from a database row."""
        detail = dict(row.get('detail') or {})
        actor_id = row.get('actor_id')
        actor_display_name = cls._display_value(row, 'actor_display_name')
        if actor_display_name is None:
            actor_display_name = actor_display_fallback(actor_id)
        resource_display_text = cls._display_value(row, 'resource_display_text')
        if resource_display_text is None:
            resource_display_text = resource_display_fallback(row.get('resource_type'))
        detail_display_text = cls._display_value(row, 'detail_display_text')

        return cls(
            id=uuid.UUID(str(row['id'])),
            company_id=uuid.UUID(str(row['company_id'])),
            actor_id=uuid.UUID(str(actor_id)) if actor_id else None,
            action=str(row['action']),
            resource_type=str(row['resource_type']),
            resource_id=str(row['resource_id']) if row.get('resource_id') else None,
            detail=detail,
            created_at=row['created_at'],
            actor_display_name=actor_display_name,
            resource_display_text=resource_display_text,
            detail_display_text=detail_display_text or detail_display_fallback(),
        )


__all__ = [
    'AuditLogEntry',
    'actor_display_fallback',
    'detail_display_fallback',
    'resource_display_fallback',
]
