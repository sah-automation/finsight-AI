"""Unit tests for the _step_span module (internal helpers).

Covers the helper functions used by run_traced_step to ensure
full branch coverage of error-handling paths.
"""

from __future__ import annotations

import asyncio
from typing import Never

from finsight.application._step_span import _await_step, _step_extra_attributes


def test_await_step_returns_sync_result_directly() -> None:
    """Sync callables are returned without awaiting (line 89)."""
    sync_result: dict[str, str] = {'status': 'done'}

    def sync_step() -> dict[str, str]:
        return sync_result

    result = asyncio.run(_await_step(sync_step))
    assert result is sync_result


def test_await_step_awaits_async_result() -> None:
    """Async callables are awaited and their result returned."""
    async_result: dict[str, str] = {'status': 'async done'}

    async def async_step() -> dict[str, str]:
        return async_result

    result = asyncio.run(_await_step(async_step))
    assert result is async_result


def test_step_extra_attributes_returns_none_when_no_attributes() -> None:
    """No attributes callable returns None (line 75)."""
    result = _step_extra_attributes(None, 'success', {})
    assert result is None


def test_step_extra_attributes_returns_none_on_failure() -> None:
    """Attributes are skipped on failure outcome (line 75)."""
    result = _step_extra_attributes(lambda _: {'extra': 1}, 'failure', {})
    assert result is None


def test_step_extra_attributes_calls_callable_on_success() -> None:
    """Callable attributes are invoked with result on success (line 78)."""
    captured: dict[str, object] = {}

    def attr_fn(result: object) -> dict[str, str]:
        captured['result'] = result
        return {'key': 'value'}

    result = _step_extra_attributes(attr_fn, 'success', {'data': 'test'})
    assert result == {'key': 'value'}
    assert captured['result'] == {'data': 'test'}


def test_step_extra_attributes_returns_dict_from_mapping() -> None:
    """Plain mapping attributes are returned as dict (line 78)."""
    result = _step_extra_attributes({'key': 'value'}, 'success', {})
    assert result == {'key': 'value'}


def test_step_extra_attributes_returns_none_on_callable_exception() -> None:
    """Exceptions in callable attributes are caught, returns None (lines 79-80)."""

    def broken_attr_fn(result) -> Never:
        raise ValueError('boom')

    result = _step_extra_attributes(broken_attr_fn, 'success', {})
    assert result is None


def test_step_extra_attributes_returns_none_on_empty_extra() -> None:
    """Empty extra dict returns None (line 81)."""
    result = _step_extra_attributes(lambda _: {}, 'success', {})
    assert result is None

    result = _step_extra_attributes({}, 'success', {})
    assert result is None
