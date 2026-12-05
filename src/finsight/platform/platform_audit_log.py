"""Audit log wrapper for platform CLI operations.

Adds the 'platform' actor marker to all audit log entries.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from finsight.domain.ports.audit_log import AuditLog


class PlatformAuditLog:
    """Wrapper around AuditLog that adds platform actor context."""

    def __init__(self, audit_log: AuditLog, platform_admin_email: str) -> None:
        self._audit_log = audit_log
        self._platform_admin_email = platform_admin_email

    def _add_platform_context(self, kwargs: dict[str, Any]) -> dict[str, Any]:
        """Add platform actor fields to audit log kwargs."""
        kwargs = dict(kwargs)
        kwargs.setdefault('actor_type', 'platform')
        kwargs.setdefault('actor_id', f'platform-admin-{self._platform_admin_email}')
        kwargs.setdefault('actor', 'platform')
        return kwargs

    async def append(self, *args: Any, **kwargs: Any) -> Any:
        """Append an audit event with platform actor context."""
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.append(*args, **kwargs)

    async def append_event(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.append_event(*args, **kwargs)

    async def record(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.record(*args, **kwargs)

    async def record_event(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.record_event(*args, **kwargs)

    async def write(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.write(company_id, *args, **kwargs)

    async def write_event(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.write_event(company_id, *args, **kwargs)

    async def log(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.log(*args, **kwargs)

    async def create(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.create(company_id, *args, **kwargs)

    async def emit(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.emit(*args, **kwargs)

    async def put(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.put(*args, **kwargs)

    # Source-view specific helpers (not used by platform tool but kept for interface compatibility)
    async def append_source_view(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.append_source_view(*args, **kwargs)

    async def record_source_view(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.record_source_view(*args, **kwargs)

    async def log_source_view(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.log_source_view(*args, **kwargs)

    async def write_source_view(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.write_source_view(company_id, *args, **kwargs)

    async def record_source_view_event(self, *args: Any, **kwargs: Any) -> Any:
        kwargs = self._add_platform_context(kwargs)
        return await self._audit_log.record_source_view_event(*args, **kwargs)


def build_platform_audit_log(audit_log: AuditLog, platform_admin_email: str) -> PlatformAuditLog:
    """Build a PlatformAuditLog wrapper."""
    return PlatformAuditLog(audit_log, platform_admin_email)


__all__ = ['PlatformAuditLog', 'build_platform_audit_log']
