"""Audit Log paginator (Phase 2.6)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .audit_log_entry_response import AuditLogEntryResponse


class AuditLogPaginator:
    """Opaque cursor pagination for the audit log list endpoint."""

    def __init__(self, *, default_page_size: int, max_page_size: int) -> None:
        self._default_page_size = default_page_size
        self._max_page_size = max_page_size

    def paginate(
        self,
        items: list[AuditLogEntryResponse],
        *,
        limit: int | None,
        cursor: str | None,
    ) -> tuple[list[AuditLogEntryResponse], str | None]:
        """Return the requested page and an opaque cursor for the next page."""
        page_size = self.resolve_limit(limit)
        # The adapter already returns a page with next_cursor, so we just pass through
        # This paginator is mainly for limit validation; the adapter handles cursor logic
        return items[:page_size], cursor

    def resolve_limit(self, limit: int | None) -> int:
        """Validate the requested page size against configured bounds."""
        resolved = self._default_page_size if limit is None else int(limit)
        if resolved < 1 or resolved > self._max_page_size:
            raise ValueError(f'limit must be between 1 and {self._max_page_size}.')
        return resolved


__all__ = ['AuditLogPaginator']
