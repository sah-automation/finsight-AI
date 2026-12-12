"""Ingestion worker Lambda entrypoints.

Each worker handles a specific Step Functions task. The handler receives the
step name from the event and dispatches to the appropriate step worker from
the composition container.
"""

from .worker import handler

__all__ = ['handler']
