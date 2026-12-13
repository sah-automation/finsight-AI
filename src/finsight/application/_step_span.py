"""Shared step-span emission helper for application orchestrators.

Emits one completion span per orchestration step after the step runs, carrying
``duration_ms`` and ``outcome``. Orchestration behaviour and answers are
unchanged; this is presentation-only instrumentation.
"""

from __future__ import annotations

import inspect
import time
from typing import TYPE_CHECKING, Any

from finsight.core.logging import get_trace_id

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_TRACER_METHOD_NAMES = (
    'start_span',
    'span',
    'emit_span',
    'trace',
    'trace_operation',
    'record_span',
    'emit',
    'record',
)


def _tracer_method(tracer: Any) -> Any:
    """Return the first callable span-emission method on *tracer*, else None."""
    for name in _TRACER_METHOD_NAMES:
        candidate = getattr(tracer, name, None)
        if callable(candidate):
            return candidate
    return None


async def emit_step_span(  # noqa: PLR0913
    tracer: Any,
    company_id: Any,
    operation: str,
    *,
    duration_ms: float,
    outcome: str,
    attributes: dict[str, object] | None = None,
) -> None:
    """Emit a completion span with timing, outcome and caller attributes."""
    if tracer is None:
        return
    method = _tracer_method(tracer)
    if method is None:
        return
    try:
        span_attributes: dict[str, Any] = {'duration_ms': duration_ms, 'outcome': outcome}
        if attributes:
            span_attributes.update(attributes)
        trace_id = get_trace_id()
        if trace_id is not None:
            span_attributes['trace_id'] = trace_id
        res = method(company_id, operation, attributes=span_attributes)
        if inspect.isawaitable(res):
            await res
    except Exception:  # noqa: BLE001 - tracing is best-effort
        return


def _step_extra_attributes(
    attributes: Mapping[str, object] | Callable[[Any], Mapping[str, object]] | None,
    outcome: str,
    result: Any,
) -> dict[str, object] | None:
    """Resolve caller attributes for a successful step; never for a failure."""
    if attributes is None or outcome != 'success':
        return None
    try:
        extra = attributes(result) if callable(attributes) else attributes
    except Exception:  # noqa: BLE001 - tracing is best-effort
        return None
    return dict(extra) if extra else None


async def _await_step(step: Any) -> Any:
    """Run a step that may be sync or async and return its result."""
    result = step()
    if inspect.isawaitable(result):
        return await result
    return result


async def run_traced_step(
    tracer: Any, company_id: Any, operation: str, step: Any, *, attributes: Any = None
) -> Any:
    """Run one step, then emit its completion span.

    Failed steps still produce a failure span; ``attributes`` (a mapping or a
    result callable) is skipped on failure.
    """
    if tracer is None:
        return await _await_step(step)
    started = time.perf_counter()
    outcome = 'success'
    result: Any = None
    try:
        result = await _await_step(step)
        return result  # noqa: TRY300
    except Exception:
        outcome = 'failure'
        raise
    finally:
        duration_ms = (time.perf_counter() - started) * 1000.0
        extra = _step_extra_attributes(attributes, outcome, result)
        await emit_step_span(
            tracer,
            company_id,
            operation,
            duration_ms=duration_ms,
            outcome=outcome,
            attributes=extra,
        )


__all__ = ['emit_step_span', 'run_traced_step']
