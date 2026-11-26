"""Value object representing a paginated page of audit log entries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .audit_log_entry import AuditLogEntry


@dataclass(frozen=True, slots=True)
class AuditLogPage:
    """Paginated page of audit log entries."""

    items: list[AuditLogEntry]
    next_cursor: str | None


__all__ = ['AuditLogPage']
