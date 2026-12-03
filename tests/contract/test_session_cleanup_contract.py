"""Every request must release its task-scoped DB session after responding."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.entrypoints.api.app import _install_app_wiring

pytestmark = pytest.mark.contract


class _FakeScopedSession:
    def __init__(self) -> None:
        self.remove_tasks: list[asyncio.Task[Any] | None] = []

    async def remove(self) -> None:
        self.remove_tasks.append(asyncio.current_task())


def test_request_releases_session_in_the_endpoint_task() -> None:
    app = FastAPI()
    session = _FakeScopedSession()
    container = SimpleNamespace(session=session, tracing=None)
    endpoint_tasks: list[asyncio.Task[Any] | None] = []

    @app.get('/probe')
    async def probe() -> dict[str, str]:
        endpoint_tasks.append(asyncio.current_task())
        return {'ok': 'true'}

    _install_app_wiring(app, container)

    response = TestClient(app).get('/probe')

    assert response.status_code == 200
    assert len(session.remove_tasks) == 1
    assert session.remove_tasks == endpoint_tasks
