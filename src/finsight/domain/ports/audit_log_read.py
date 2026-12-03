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
        query: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> AuditLogPage:
        """List audit log entries for one company.

        Args:
            company_id: Company identifier for isolation.
            action: Optional action types (OR logic).
            actor_id: Optional actor/user ID.
            resource_type/resource_id: Optional resource filters.
            from_ts/to_ts: Optional inclusive date bounds.
            query: Optional case-insensitive display-text search.
            limit: Maximum entries (1-100, default 50).
            cursor: Opaque pagination cursor.

        Returns:
            AuditLogPage with items and next_cursor.
        """
        raise NotImplementedError

    @abstractmethod
    async def list_actions(self, company_id: UUID) -> list[str]:
        """List distinct audit action values available to one company."""
        raise NotImplementedError


__all__ = ['AuditLogRead']
