"""Port for reading audit log entries."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from uuid import UUID

    from finsight.domain.value_objects.audit_log_page import AuditLogPage


class AuditLogRead(ABC):
    """Read-only port for querying audit log entries.

    Implementations must respect company isolation (RLS) and support
    filtering and cursor-based pagination.
    """

    @abstractmethod
    async def list_entries(  # noqa: PLR0913
        self,
        company_id: UUID,
        *,
        action: list[str] | None = None,
        actor_id: UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        from_ts: Any | None = None,
        to_ts: Any | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> AuditLogPage:
        """List audit log entries for a company with filtering and pagination.

        Args:
            company_id: Company identifier for isolation.
            action: Optional list of action types to filter (OR logic).
            actor_id: Optional actor/user ID to filter by.
            resource_type: Optional resource type to filter by.
            resource_id: Optional resource ID to filter by.
            from_ts: Optional start timestamp (inclusive) for date range filter.
            to_ts: Optional end timestamp (inclusive) for date range filter.
            limit: Maximum number of entries to return (1-100, default 50).
            cursor: Opaque cursor for pagination.

        Returns:
            AuditLogPage containing items and next_cursor for pagination.
        """
        raise NotImplementedError


__all__ = ['AuditLogRead']
