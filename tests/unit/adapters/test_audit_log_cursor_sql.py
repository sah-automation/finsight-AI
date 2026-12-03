"""SQL-bound parameters for the Postgres audit log cursor."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from finsight.adapters.audit.postgres_audit_log_read import (
    PostgresAuditLogRead,
    _encode_cursor,
)


class _EmptyResult:
    def fetchall(self) -> list[Any]:
        return []


class _CapturingSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, statement: object, params: dict[str, Any] | None = None) -> _EmptyResult:
        self.calls.append((str(statement), dict(params or {})))
        return _EmptyResult()

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


async def test_cursor_timestamp_is_bound_as_datetime() -> None:
    created_at = datetime(2026, 11, 29, 14, 47, 7, 489577, tzinfo=UTC)
    cursor = _encode_cursor(created_at, uuid4())
    session = _CapturingSession()
    repository = PostgresAuditLogRead(session=session)

    await repository.list_entries(uuid4(), limit=8, cursor=cursor)

    query_params = next(
        params for statement, params in session.calls if 'FROM audit_logs' in statement
    )
    assert isinstance(query_params['cursor_created_at'], datetime)
    assert query_params['cursor_created_at'] == created_at
