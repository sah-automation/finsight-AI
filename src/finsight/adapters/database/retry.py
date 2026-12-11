"""Retry utilities for transient database errors."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable  # noqa: TC003
from dataclasses import dataclass
from functools import wraps
from typing import Any, TypeVar

# isort: off
# fmt: off


_LOGGER = logging.getLogger(__name__)

T = TypeVar('T')


@dataclass(frozen=True, slots=True)
class _RetryConfig:
    max_attempts: int = 3
    base_delay: float = 0.1
    max_delay: float = 1.0


# Transient error codes/types that warrant a retry
_TRANSIENT_ERROR_TYPES = (
    'InterfaceError',  # connection is closed, connection lost
    'OperationalError',  # server closed connection, connection timeout
    'DBAPIError',  # generic DBAPI error
)

_TRANSIENT_ERROR_MESSAGES = (
    'connection is closed',
    'connection was closed',
    'connection lost',
    'server closed the connection',
    'connection timeout',
    'timeout expired',
    'could not connect',
    'connection refused',
    'broken pipe',
    'connection reset',
)


def _is_transient_error(exc: BaseException) -> bool:
    """Check if an exception is a transient database error worth retrying."""
    exc_type = type(exc).__name__
    if exc_type in _TRANSIENT_ERROR_TYPES:
        return True
    exc_str = str(exc).lower()
    return any(msg in exc_str for msg in _TRANSIENT_ERROR_MESSAGES)


async def retry_transient_db[T](
    func: Callable[..., Any],
    *args: Any,
    max_attempts: int = 3,
    base_delay: float = 0.1,
    max_delay: float = 1.0,
    **kwargs: Any,
) -> T:
    """Execute a function with retry for transient database errors."""
    config = _RetryConfig(
        max_attempts=max_attempts,
        base_delay=base_delay,
        max_delay=max_delay,
    )
    return await _retry_loop(func, args, kwargs, config=config)


async def _retry_loop[T](
    func: Callable[..., Any],
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    *,
    config: _RetryConfig,
) -> T:
    """Internal retry loop implementation."""
    last_exc: BaseException | None = None
    delay = config.base_delay

    for attempt in range(1, config.max_attempts + 1):
        try:
            return await func(*args, **kwargs)  # type: ignore[no-any-return]
        except BaseException as exc:
            last_exc = exc
            if attempt == config.max_attempts:
                _log_max_attempts_reached(config, exc)
                raise
            if not _is_transient_error(exc):
                _log_non_transient_error(exc)
                raise
            _log_transient_error(attempt, config, delay, exc)
            await asyncio.sleep(delay)
            delay = min(delay * 2, config.max_delay)

    assert last_exc is not None
    raise last_exc


def _log_max_attempts_reached(config: _RetryConfig, exc: BaseException) -> None:
    _LOGGER.warning(
        'Database operation failed after %d attempts: %s',
        config.max_attempts,
        type(exc).__name__,
    )


def _log_non_transient_error(exc: BaseException) -> None:
    _LOGGER.debug(
        'Non-transient database error, not retrying: %s',
        type(exc).__name__,
    )


def _log_transient_error(
    attempt: int,
    config: _RetryConfig,
    delay: float,
    exc: BaseException,
) -> None:
    _LOGGER.debug(
        'Transient database error on attempt %d/%d, retrying in %.2fs: %s',
        attempt,
        config.max_attempts,
        delay,
        type(exc).__name__,
    )


def with_db_retry(
    max_attempts: int = 3,
    base_delay: float = 0.1,
    max_delay: float = 1.0,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator to add transient database error retry to an async function."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            return await retry_transient_db(
                func,
                *args,
                max_attempts=max_attempts,
                base_delay=base_delay,
                max_delay=max_delay,
                **kwargs,
            )

        return wrapper

    return decorator
