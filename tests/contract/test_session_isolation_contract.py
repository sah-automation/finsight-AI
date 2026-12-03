"""Concurrent requests must not share one async DB session."""

from __future__ import annotations

import asyncio

import pytest

from finsight.composition.container import build_session
from finsight.core.config.loader import load_config

pytestmark = pytest.mark.contract


async def test_build_session_scopes_sessions_to_the_current_task() -> None:
    session = build_session(config=load_config('test'))
    assert session is not None
    assert session.registry.scopefunc is asyncio.current_task

    async def current_session() -> object:
        return session()

    first, second = await asyncio.gather(current_session(), current_session())
    assert first is not second

    await session.remove()
    engine = getattr(session, '_engine', None)
    if engine is not None:
        await engine.dispose()
