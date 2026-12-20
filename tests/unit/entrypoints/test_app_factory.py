"""Tests for the FastAPI application factory and its provider wiring."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from finsight.core.config import load_config
from finsight.entrypoints.api import app as app_module
from finsight.entrypoints.api import main as main_module

if TYPE_CHECKING:
    import pytest


def test_create_app_initialises_providers_with_the_built_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = object()
    captured: dict[str, Any] = {}

    config = SimpleNamespace(
        observability=SimpleNamespace(
            log_level='INFO', log_format='json', service_name='finsight-ai'
        ),
        switches=None,
    )
    monkeypatch.setattr(app_module, 'load_config', lambda: config)
    monkeypatch.setattr(app_module, 'build_container', lambda *_args, **_kwargs: container)
    monkeypatch.setattr(
        app_module.providers,
        'init',
        lambda value: captured.setdefault('value', value),
    )
    monkeypatch.setattr(app_module, 'configure_logging', lambda **_kwargs: None)

    app_module.create_app()

    assert captured['value'] is container


def test_main_exposes_app_on_first_access(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = object()
    monkeypatch.setattr(main_module, '_get_app', lambda: sentinel)

    assert main_module.app is sentinel


def test_create_app_logs_all_active_switch_values(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    config = load_config('test')
    monkeypatch.setattr(app_module, 'load_config', lambda: config)
    monkeypatch.setattr(app_module, 'build_container', lambda *_args, **_kwargs: object())
    monkeypatch.setattr(app_module.providers, 'init', lambda _value: None)
    monkeypatch.setattr(app_module, 'configure_logging', lambda **_kwargs: None)

    with caplog.at_level(logging.INFO, logger=app_module.__name__):
        app_module.create_app()

    records = [
        record for record in caplog.records if record.message.startswith('Active switch values:')
    ]
    assert records, 'expected an active-switch startup log record'
    logged = getattr(records[-1], 'switches', {})
    assert 'parallel_steps' in logged
    assert 'question_flow.structured_blocks_enabled' in logged
    assert 'question_flow.understand_mode' in logged
