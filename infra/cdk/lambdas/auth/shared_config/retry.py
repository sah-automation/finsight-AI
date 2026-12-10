"""Retry decorator for database operations."""

from __future__ import annotations

import functools
import logging
import time
from typing import TYPE_CHECKING, ParamSpec, TypeVar

import psycopg2

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

P = ParamSpec('P')
R = TypeVar('R')


def with_db_retry(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 10.0,
    exceptions: tuple[type[Exception], ...] = (psycopg2.OperationalError, psycopg2.InterfaceError),
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator that retries database operations with exponential backoff.

    Args:
        max_attempts: Maximum number of attempts (default 3)
        base_delay: Initial delay in seconds (default 1.0)
        max_delay: Maximum delay in seconds (default 10.0)
        exceptions: Exception types to retry on (default: psycopg2 connection errors)

    Returns:
        Decorated function with retry logic.
    """

    def decorator(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            last_exception: Exception | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt == max_attempts:
                        logger.warning(
                            'Database operation failed after %d attempts: %s',
                            max_attempts,
                            e,
                        )
                        raise
                    delay = min(base_delay * (2 ** (attempt - 1)), max_delay)
                    logger.warning(
                        'Database operation attempt %d/%d failed: %s. Retrying in %.1fs...',
                        attempt,
                        max_attempts,
                        e,
                        delay,
                    )
                    time.sleep(delay)
            # This should never be reached, but satisfies type checker
            assert last_exception is not None
            raise last_exception

        return wrapper

    return decorator
