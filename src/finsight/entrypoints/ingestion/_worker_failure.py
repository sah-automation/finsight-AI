"""Failure handling helpers for ingestion Step Functions worker."""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any, NoReturn

_LOGGER = logging.getLogger(__name__)


def event_identifiers(event: dict[str, Any]) -> dict[str, str]:
    """Best-effort identifiers for failure logging / terminal state updates."""
    identifiers: dict[str, str] = {}
    sources: list[dict[str, Any]] = [event]
    state = event.get('state')
    if isinstance(state, dict):
        sources.append(state)
        nested = state.get('context')
        if isinstance(nested, dict):
            sources.append(nested)
    context = event.get('context')
    if isinstance(context, dict):
        sources.append(context)
    for key in ('company_id', 'document_id', 'version_id', 'key', 'bucket'):
        for source in sources:
            value = source.get(key)
            if value is None:
                continue
            text = str(value).strip()
            if text:
                identifiers[key] = text
                break
    return identifiers


def is_permanent_failure(exc: BaseException) -> bool:
    retryable = getattr(exc, 'retryable', None)
    if retryable is False:
        return True
    if retryable is True:
        return False
    name = type(exc).__name__
    if name in {
        'SourceObjectNotFoundError',
        'DocumentVersionNotFoundError',
        'ValidationError',
        'InvalidStateTransitionError',
        'ProgrammingError',
        'DataError',
        'IntegrityError',
        'NotSupportedError',
        'StatementError',
    }:
        return True
    # SQL syntax/schema errors are not transient.
    msg = str(exc).lower()
    if 'syntax error' in msg or 'undefinedcolumn' in msg.replace('_', ''):
        return True
    # Serialization bugs are deterministic and should fail the version, not leave it stuck.
    return name == 'TypeError' and 'not json serializable' in msg


async def _call_updater(
    updater: Any, company_id: str, version_id: str, payload: dict[str, str]
) -> bool:
    for attempt in (
        lambda m=updater: m(company_id, version_id, **payload),
        lambda m=updater: m(company_id=company_id, version_id=version_id, **payload),
        lambda m=updater: m(company_id=company_id, id=version_id, **payload),
    ):
        try:
            result = attempt()  # type: ignore[no-untyped-call]
        except TypeError:
            continue
        except Exception:
            _LOGGER.debug('Version failure mark attempt failed', exc_info=True)
            continue
        if inspect.isawaitable(result):
            await result
        return True
    return False


async def _mark_failed(repo: Any, company_id: str, version_id: str) -> bool:
    payload = {'state': 'failed'}
    for name in (
        'update_document_version_state',
        'update_document_version',
        'update_version',
        'update',
    ):
        updater = getattr(repo, name, None)
        if callable(updater) and await _call_updater(updater, company_id, version_id, payload):
            return True
    return False


def _should_mark_failed(exc: BaseException, retry_count: int | None, max_attempts: int) -> bool:
    """Decide whether to mark the version failed for this exception."""
    is_last_retry = retry_count is not None and retry_count >= max_attempts - 1
    return is_permanent_failure(exc) or is_last_retry


async def _mark_version_failed_impl(container: Any, event: dict[str, Any]) -> None:
    """Mark version failed using the container's document repository."""
    ids = event_identifiers(event)
    company_id = ids.get('company_id')
    version_id = ids.get('version_id')
    if not company_id or not version_id:
        return
    repo = getattr(container, 'document_repository', None)
    if repo is None:
        return
    try:
        await _mark_failed(repo, company_id, version_id)
    except Exception:
        _LOGGER.warning(
            'Failed to mark version as failed after ingestion error',
            extra={'company_id': company_id, 'version_id': version_id},
            exc_info=True,
        )


async def mark_version_failed(
    container: Any,
    event: dict[str, Any],
    exc: BaseException,
    *,
    retry_count: int | None = None,
    max_attempts: int = 3,
) -> None:
    """Best-effort terminal failure mark so stuck-processing versions are visible.

    On the last retry attempt (retry_count >= max_attempts - 1), mark the version
    as failed for ANY exception, not just permanent failures. This prevents
    versions from staying in 'processing' after retries are exhausted.
    """
    if _should_mark_failed(exc, retry_count, max_attempts):
        await _mark_version_failed_impl(container, event)


def handle_error(
    get_container: Any, exc: BaseException, event: dict[str, Any] | None = None
) -> NoReturn:
    """Log an ingestion failure and re-raise so Step Functions Catch/DLQ applies."""
    ids = event_identifiers(event or {})
    _LOGGER.error('Ingestion step failed: %s ids=%s', exc, ids, exc_info=exc)
    if event is not None:
        try:
            container = get_container()
            retry_count = event.get('retry_count')
            retry_count = int(retry_count) if isinstance(retry_count, (int, float)) else None
            asyncio.run(mark_version_failed(container, event, exc, retry_count=retry_count))
        except RuntimeError:
            # Should not happen in Lambda sync handler; preserve original failure.
            _LOGGER.warning('Could not mark version failed (event loop running)', exc_info=True)
        except Exception:
            _LOGGER.warning('Could not mark version failed', exc_info=True)
    raise exc
