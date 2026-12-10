"""Tests for the API Lambda handler's event-loop lifecycle.

A warm Lambda execution environment must run every invocation on the same
event loop. The composition container caches an async SQLAlchemy engine (and
other loop-bound primitives); a fresh loop per invocation leaves the engine's
asyncpg connections attached to a dead loop, so the second call fails with
"another operation is in progress" or "attached to a different loop".
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from finsight.entrypoints.api import main

if TYPE_CHECKING:
    import pytest


async def _record_loop(
    loops: list[asyncio.AbstractEventLoop], app: Any, event: dict[str, Any], context: Any
) -> dict[str, Any]:
    loops.append(asyncio.get_running_loop())
    return {'statusCode': 200, 'headers': {}, 'isBase64Encoded': False, 'body': '{}'}


def test_warm_invocations_reuse_the_same_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loops: list[asyncio.AbstractEventLoop] = []

    async def fake_asgi_response(app: Any, event: dict[str, Any], context: Any) -> dict[str, Any]:
        return await _record_loop(loops, app, event, context)

    monkeypatch.setattr(main, '_get_app', object)
    monkeypatch.setattr(main, '_asgi_response', fake_asgi_response)

    main.handler({}, None)
    main.handler({}, None)

    assert len(loops) == 2
    assert loops[0] is loops[1], 'a warm Lambda must reuse one event loop between invocations'
    assert not loops[0].is_closed(), 'the shared loop must stay open between invocations'
