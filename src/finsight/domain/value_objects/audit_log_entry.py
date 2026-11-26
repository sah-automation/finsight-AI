"""Value object representing a single audit log entry."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime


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
    """

    id: uuid.UUID
    company_id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    detail: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> AuditLogEntry:
        """Create an AuditLogEntry from a database row."""
        return cls(
            id=uuid.UUID(str(row['id'])),
            company_id=uuid.UUID(str(row['company_id'])),
            actor_id=uuid.UUID(str(row['actor_id'])) if row.get('actor_id') else None,
            action=str(row['action']),
            resource_type=str(row['resource_type']),
            resource_id=str(row['resource_id']) if row.get('resource_id') else None,
            detail=dict(row.get('detail') or {}),
            created_at=row['created_at'],
        )


__all__ = ['AuditLogEntry']
