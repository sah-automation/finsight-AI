"""Postgres/Aurora audit log read adapter implementing the AuditLogRead port."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any, override
from uuid import UUID

from finsight.adapters.base import BaseRepository
from finsight.domain.ports.audit_log_read import AuditLogRead
from finsight.domain.value_objects.audit_log_entry import AuditLogEntry
from finsight.domain.value_objects.audit_log_page import AuditLogPage

# Constants for limit validation
DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MIN_LIMIT = 1


@dataclass(frozen=True, slots=True)
class _CursorPayload:
    """Decoded cursor payload."""

    created_at: str
    id: UUID


@dataclass(frozen=True, slots=True)
class _ListEntriesParams:
    """Parameters for list_entries query."""

    company_id: UUID
    action: list[str] | None = None
    actor_id: UUID | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    from_ts: Any | None = None
    to_ts: Any | None = None
    limit: int = DEFAULT_LIMIT
    cursor: str | None = None


def _encode_cursor(created_at: Any, entry_id: UUID) -> str:
    """Encode cursor as base64 JSON of created_at and id."""
    payload = json.dumps(
        {'created_at': str(created_at), 'id': str(entry_id)},
        separators=(',', ':'),
    ).encode('utf-8')
    return base64.urlsafe_b64encode(payload).rstrip(b'=').decode('ascii')


def _decode_cursor(cursor: str) -> _CursorPayload:
    """Decode cursor into created_at string and UUID."""
    try:
        padding = '=' * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(cursor + padding).decode('utf-8'))
    except (TypeError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError('Invalid cursor.') from exc
    if not isinstance(payload, dict) or 'created_at' not in payload or 'id' not in payload:
        raise ValueError('Invalid cursor.')
    return _CursorPayload(created_at=payload['created_at'], id=UUID(str(payload['id'])))


def _validate_limit(limit: int) -> None:
    """Validate limit is within bounds."""
    if limit < MIN_LIMIT or limit > MAX_LIMIT:
        raise ValueError(f'limit must be between {MIN_LIMIT} and {MAX_LIMIT}.')


def _build_where_clauses(  # noqa: PLR0913
    company_id: UUID,
    *,
    action: list[str] | None = None,
    actor_id: UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    from_ts: Any | None = None,
    to_ts: Any | None = None,
    cursor: _CursorPayload | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Build WHERE clauses and parameters for the query."""
    where_clauses = ['company_id = :company_id']
    params: dict[str, Any] = {'company_id': str(company_id)}

    if action:
        placeholders = ', '.join(f':action_{i}' for i in range(len(action)))
        where_clauses.append(f'action IN ({placeholders})')
        for i, a in enumerate(action):
            params[f'action_{i}'] = a

    if actor_id:
        where_clauses.append('actor_id = :actor_id')
        params['actor_id'] = str(actor_id)

    if resource_type:
        where_clauses.append('resource_type = :resource_type')
        params['resource_type'] = resource_type

    if resource_id:
        where_clauses.append('resource_id = :resource_id')
        params['resource_id'] = resource_id

    if from_ts:
        where_clauses.append('created_at >= :from_ts')
        params['from_ts'] = from_ts

    if to_ts:
        where_clauses.append('created_at <= :to_ts')
        params['to_ts'] = to_ts

    if cursor:
        where_clauses.append(
            '(created_at < :cursor_created_at OR '
            '(created_at = :cursor_created_at AND id < :cursor_id))'
        )
        params['cursor_created_at'] = cursor.created_at
        params['cursor_id'] = str(cursor.id)

    return where_clauses, params


class PostgresAuditLogRead(BaseRepository, AuditLogRead):
    """Read-only audit log adapter with cursor pagination and filtering."""

    def __init__(self, session: Any | None = None, **kwargs: Any) -> None:
        super().__init__(session, **kwargs)
        # In-memory store for contract tests (when no session)
        self._memory: list[dict[str, Any]] = []

    @override
    async def list_entries(
        self,
        company_id: UUID,
        *,
        action: list[str] | None = None,
        actor_id: UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        from_ts: Any | None = None,
        to_ts: Any | None = None,
        limit: int = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> AuditLogPage:
        params = _ListEntriesParams(
            company_id=company_id,
            action=action,
            actor_id=actor_id,
            resource_type=resource_type,
            resource_id=resource_id,
            from_ts=from_ts,
            to_ts=to_ts,
            limit=limit,
            cursor=cursor,
        )
        _validate_limit(params.limit)
        return (
            self._list_entries_memory(params)
            if self._session is None
            else await self._list_entries_db(params)
        )

    async def _list_entries_db(self, params: _ListEntriesParams) -> AuditLogPage:
        """Database implementation of list_entries."""
        cursor_payload = _decode_cursor(params.cursor) if params.cursor else None
        where_clauses, query_params = _build_where_clauses(
            params.company_id,
            action=params.action,
            actor_id=params.actor_id,
            resource_type=params.resource_type,
            resource_id=params.resource_id,
            from_ts=params.from_ts,
            to_ts=params.to_ts,
            cursor=cursor_payload,
        )
        query_params['limit'] = params.limit + 1  # Fetch one extra to detect next page

        entries = await self._execute_query(where_clauses, query_params)

        # Determine next cursor
        next_cursor = None
        if len(entries) > params.limit:
            entries = entries[: params.limit]
            last_entry = entries[-1]
            next_cursor = _encode_cursor(last_entry.created_at, last_entry.id)

        return AuditLogPage(items=entries, next_cursor=next_cursor)

    async def _execute_query(
        self, where_clauses: list[str], params: dict[str, Any]
    ) -> list[AuditLogEntry]:
        """Execute the query and convert rows to entries."""
        where_sql = ' AND '.join(where_clauses)
        sql = f"""
            SELECT id, company_id, actor_id, action, resource_type, resource_id, detail, created_at
            FROM audit_logs
            WHERE {where_sql}
            ORDER BY created_at DESC, id DESC
            LIMIT :limit
        """  # noqa: S608

        try:
            result = await self._execute(sql, params)
            rows = await self._fetchall(result)
        except Exception as exc:
            raise RuntimeError('Failed to query audit logs.') from exc

        return [AuditLogEntry.from_row(dict(row._mapping)) for row in rows]

    def _list_entries_memory(self, params: _ListEntriesParams) -> AuditLogPage:
        """In-memory implementation for contract tests."""
        entries = [e for e in self._memory if str(e.get('company_id')) == str(params.company_id)]

        if params.action:
            entries = [e for e in entries if e.get('action') in params.action]
        if params.actor_id:
            entries = [e for e in entries if str(e.get('actor_id') or '') == str(params.actor_id)]
        if params.resource_type:
            entries = [e for e in entries if e.get('resource_type') == params.resource_type]
        if params.resource_id:
            entries = [e for e in entries if str(e.get('resource_id') or '') == params.resource_id]
        if params.from_ts:
            entries = [e for e in entries if e.get('created_at') >= params.from_ts]
        if params.to_ts:
            entries = [e for e in entries if e.get('created_at') <= params.to_ts]

        # Sort by created_at DESC, id DESC
        entries.sort(key=lambda e: (str(e.get('created_at')), str(e.get('id'))), reverse=True)

        # Cursor pagination
        if params.cursor:
            try:
                cursor_payload = _decode_cursor(params.cursor)
                filtered = []
                for e in entries:
                    e_created = str(e.get('created_at'))
                    e_id = str(e.get('id'))
                    if e_created < cursor_payload.created_at or (
                        e_created == cursor_payload.created_at and e_id < str(cursor_payload.id)
                    ):
                        filtered.append(e)
                entries = filtered
            except ValueError as exc:
                raise ValueError('Invalid cursor.') from exc

        # Take limit + 1 to detect next page
        page_entries = entries[: params.limit + 1]
        next_cursor = None
        if len(page_entries) > params.limit:
            page_entries = page_entries[: params.limit]
            last = page_entries[-1]
            next_cursor = _encode_cursor(last.get('created_at'), UUID(str(last.get('id'))))

        return AuditLogPage(
            items=[AuditLogEntry.from_row(e) for e in page_entries],
            next_cursor=next_cursor,
        )

    # For contract tests: allow adding entries to memory store
    def _add_memory_entry(self, entry: dict[str, Any]) -> None:
        self._memory.append(entry)


# Backwards-friendly aliases
PostgresAuditLogReader = PostgresAuditLogRead
AuditLogReadAdapter = PostgresAuditLogRead
AuroraAuditLogRead = PostgresAuditLogRead

__all__ = [
    'AuditLogReadAdapter',
    'AuroraAuditLogRead',
    'PostgresAuditLogRead',
    'PostgresAuditLogReader',
]
