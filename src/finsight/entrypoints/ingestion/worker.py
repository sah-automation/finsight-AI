"""Ingestion worker Lambda handler.

This handler is invoked by Step Functions for each ingestion step. It receives
the step name from the event and dispatches to the appropriate step worker
from the composition container.

The Step Functions task sends ``Payload: {step, state}`` to the Lambda, so the
event carries the step name plus the workflow state (company_id, document_id,
version_id, key, and any inter-step context) under ``state``.

Environment variables (wired by CDK):
- OTLP_ENDPOINT: CloudWatch Logs OTLP endpoint for tracing
- OTLP_HEADERS: JSON-encoded routing headers for OTLP
- ENVIRONMENT: The config environment (development/test/staging/production)
- All config substitution variables (DOCUMENTS_BUCKET, INGESTION_QUEUE_URL, etc.)
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import uuid
from datetime import datetime
from functools import cache
from typing import Any

from finsight.composition import build_container as _build_container
from finsight.core.config import load_config as _load_config
from finsight.core.logging import configure_logging, set_switch_values

_LOGGER = logging.getLogger(__name__)
_LOGGING_CONFIGURED = False

# Map Step Functions task names to step worker keys in the container's worker_set
STEP_NAME_MAP: dict[str, str] = {
    'Scan': 'scan',
    'ReadRoute': 'read',
    'Chunk': 'chunk',
    'Delta': 'delta',
    'Embed': 'embed',
    'SaveCommit': 'save',
    'CascadeCacheClear': 'cascade',
    'Completion': 'cache',
}


def _configure_worker_logging(config: Any) -> None:
    """Configure structured logging once per warm Lambda environment."""
    global _LOGGING_CONFIGURED  # noqa: PLW0603 - one-time process-wide init
    if _LOGGING_CONFIGURED:
        return
    observability = getattr(config, 'observability', None)
    if observability is None:
        raise RuntimeError('Missing observability configuration')
    configure_logging(
        level=getattr(observability, 'log_level', None),
        format_type=getattr(observability, 'log_format', None),
        service_name=getattr(observability, 'service_name', None),
    )
    switches = getattr(config, 'switches', None)
    if switches is not None and hasattr(switches, 'model_dump'):
        values = switches.model_dump()
    elif isinstance(switches, dict):
        values = dict(switches)
    else:
        values = {}
    set_switch_values(values)
    _LOGGING_CONFIGURED = True


@cache
def _get_container() -> Any:
    """Build and cache the composition container once per warm Lambda environment."""
    config = _load_config()
    _configure_worker_logging(config)
    return _build_container(config)


def _extract_step_name(event: dict[str, Any]) -> str:
    """Extract the step name from the Step Functions event.

    The event payload from the Step Functions LambdaInvoke task contains:
    - 'step': the step name (injected by the state machine)
    - 'state': the original workflow state (company_id, document_id, etc.)

    We extract the step name and also merge the state back into the event
    so the worker receives the original workflow context.
    """
    # Direct step field (injected by state machine)
    if 'step' in event:
        step_name = str(event['step'])
        # Merge the original state back into the event for the worker. The
        # previous step's result also carries its own ``step`` field, which must
        # not overwrite the step the state machine just injected (issue #513).
        if 'state' in event and isinstance(event['state'], dict):
            for key, value in event['state'].items():
                if key == 'step':
                    continue
                event[key] = value
        return step_name

    # Fallback: check if it's the old format (direct state without step injection)
    # This handles backward compatibility if needed
    raise ValueError('Step name not found in event. Expected "step" field.')


async def _run_step(step_key: str, event: dict[str, Any]) -> dict[str, Any]:
    """Run a specific ingestion step worker."""
    container = _get_container()

    # Get the worker_set from the container
    worker_set = getattr(container, 'step_functions_worker_set', None)
    if worker_set is None:
        worker_set = getattr(container, 'workers', None)

    if worker_set is None or not hasattr(worker_set, 'get'):
        raise RuntimeError('Worker set not available in container')

    worker = worker_set.get(step_key)
    if worker is None:
        raise RuntimeError(f'Step worker "{step_key}" not found in worker set')

    # Workers expose a public handle() entrypoint. Pipeline steps delegate it
    # to their private request handler, while ScanWorker has no such private
    # method; calling the private name breaks the Scan task at runtime.
    result = await worker.handle(event)
    serialized = _serialize_for_step_functions(result)
    return serialized if isinstance(serialized, dict) else {'result': serialized}


def _resolve_step_key(step_name: str) -> str:
    """Map a Step Functions task name to the worker key."""
    return STEP_NAME_MAP.get(step_name, step_name.lower())


def _execute_step(step_key: str, event: dict[str, Any]) -> dict[str, Any]:
    """Execute the step worker and return the result."""
    return asyncio.run(_run_step(step_key, event))


def _serialize_for_step_functions(value: Any) -> Any:
    """Convert a worker result to a JSON-serializable form for Step Functions.

    Handles dataclasses, Pydantic models, datetime, UUID, and other common types.
    Returns primitives as-is, wraps non-dict objects in a dict.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    # Handle datetime before other checks (dataclass may contain datetime fields)
    if isinstance(value, datetime):
        return value.isoformat()

    # Handle UUID
    if isinstance(value, uuid.UUID):
        return str(value)

    result: Any = value
    if isinstance(value, dict):
        result = {k: _serialize_for_step_functions(v) for k, v in value.items()}
    elif isinstance(value, (list, tuple, set)):
        result = [_serialize_for_step_functions(v) for v in value]
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        result = _serialize_for_step_functions(dataclasses.asdict(value))
    elif hasattr(value, 'model_dump'):
        result = _serialize_for_step_functions(value.model_dump())
    elif hasattr(value, 'dict'):
        result = _serialize_for_step_functions(value.dict())
    elif hasattr(value, '__dict__'):
        with contextlib.suppress(TypeError, ValueError, AttributeError):
            result = _serialize_for_step_functions(vars(value))
    return result


def _handle_error(exc: BaseException) -> dict[str, Any]:
    """Handle an exception and return a Step Functions-compatible error response."""
    _LOGGER.error('Ingestion step failed: %s', exc, exc_info=exc)
    return {
        'error': type(exc).__name__,
        'cause': str(exc),
        'status': 'failed',
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entrypoint for ingestion step workers.

    Invoked by Step Functions for each task in the ingestion workflow.
    The task uses the optimized ``arn:aws:states:::lambda:invoke`` integration
    with ``Payload: {step, state}`` and ``OutputPath: $.Payload``, so the event
    is the step payload and the worker's response becomes the next state.
    """
    try:
        step_name = _extract_step_name(event)
        step_key = _resolve_step_key(step_name)

        _LOGGER.info('Running ingestion step: %s (key=%s)', step_name, step_key)

        result = _execute_step(step_key, event)

    except Exception as exc:  # noqa: BLE001 - Lambda entrypoint must catch all errors to return structured response to Step Functions
        return _handle_error(exc)
    else:
        _LOGGER.info('Completed ingestion step: %s', step_name)
        return result
