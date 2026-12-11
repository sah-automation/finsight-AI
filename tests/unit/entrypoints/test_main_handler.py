"""Tests for the Lambda handler's last-resort failure response."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from finsight.entrypoints.api import main

if TYPE_CHECKING:
    import pytest


def test_handler_failure_returns_a_generic_body_and_logs_the_cause(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _boom(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError('connection to db.internal:5432 failed for svc-api')

    monkeypatch.setattr(main, '_get_app', lambda: None)
    monkeypatch.setattr(main, '_asgi_response', lambda *_args, **_kwargs: object())
    monkeypatch.setattr(main, '_run', _boom)

    with caplog.at_level(logging.ERROR):
        response = main.handler({'path': '/users', 'httpMethod': 'GET'}, None)

    assert response['statusCode'] == 502
    assert 'db.internal' not in response['body']
    assert json.loads(response['body']) == {'message': 'Service temporarily unavailable.'}
    assert 'db.internal' in caplog.text
