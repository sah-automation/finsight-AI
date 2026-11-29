"""Concurrent requests must not share one async DB session."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy.exc import InterfaceError

from finsight.adapters.base.base_repository import BaseRepository
from finsight.composition.container import build_session
from finsight.core.config.loader import load_config

pytestmark = pytest.mark.contract


class _EmptyResult:
    def fetchone(self) -> None:
        return None

    def fetchall(self) -> list[Any]:
        return []


class _BusySession:
    """Mimics AsyncSession's refusal to run two operations at once."""

    def __init__(self) -> None:
        self.busy = False
        self.statements: list[tuple[str, dict[str, Any]]] = []

    async def execute(
        self, statement: object, params: dict[str, Any] | None = None, **_kwargs: Any
    ) -> _EmptyResult:
        if self.busy:
            raise InterfaceError(
                'cannot perform operation: another operation is in progress',
                None,
                RuntimeError('busy'),
            )
        self.busy = True
        try:
            await asyncio.sleep(0)  # force the two tasks to overlap
            self.statements.append((str(statement), dict(params or {})))
            return _EmptyResult()
        finally:
            self.busy = False

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


class _Probe(BaseRepository):
    async def probe(self, company_id: str) -> None:
        await self._set_rls_context(company_id)
        await self._execute('SELECT 1')


async def test_concurrent_probes_get_separate_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    sessions: list[_BusySession] = []

    def factory() -> _BusySession:
        session = _BusySession()
        sessions.append(session)
        return session

    monkeypatch.setattr(
        'sqlalchemy.ext.asyncio.create_async_engine', lambda *_args, **_kwargs: object()
    )
    monkeypatch.setattr(
        'sqlalchemy.ext.asyncio.async_sessionmaker', lambda *_args, **_kwargs: factory
    )

    session = build_session(config=load_config('test'))
    assert session is not None

    repo = _Probe(session=session)
    await asyncio.gather(repo.probe('company-a'), repo.probe('company-b'))

    assert len(sessions) == 2
    assert [item.statements[0][1]['company_id'] for item in sessions] == [
        'company-a',
        'company-b',
    ]
