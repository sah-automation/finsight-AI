"""Regression tests: company onboarding is not public HTTP surface (issue #425)."""

from __future__ import annotations

import importlib.util
from types import SimpleNamespace
from typing import TYPE_CHECKING

from finsight.composition import create_onboarding_use_case
from finsight.entrypoints.api import app as app_module

if TYPE_CHECKING:
    import pytest
    from fastapi import FastAPI


def _build_app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    """Build the app with the same stubs as the app-factory unit test."""
    config = SimpleNamespace(
        observability=SimpleNamespace(
            log_level='INFO', log_format='json', service_name='finsight-ai'
        ),
        switches=None,
    )
    monkeypatch.setattr(app_module, 'load_config', lambda: config)
    monkeypatch.setattr(app_module, 'build_container', lambda *_args, **_kwargs: object())
    monkeypatch.setattr(app_module.providers, 'init', lambda _container: None)
    monkeypatch.setattr(app_module, 'configure_logging', lambda **_kwargs: None)
    return app_module.create_app()


def test_public_api_has_no_onboarding_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    """No mounted route may create companies or list them over HTTP."""
    app = _build_app(monkeypatch)
    onboarding_paths = [
        path
        for path in app.openapi()['paths']
        if path == '/onboarding' or path.startswith('/onboarding/')
    ]
    assert onboarding_paths == []


def test_onboarding_api_entrypoint_module_is_removed() -> None:
    """The module holding `_is_system_admin` and the HTTP routes must be gone."""
    assert importlib.util.find_spec('finsight.entrypoints.api.onboarding') is None


def test_platform_tool_can_still_build_the_use_case_from_the_composition_root() -> None:
    """Closing the HTTP surface must not remove the application use case."""
    assert callable(create_onboarding_use_case)
