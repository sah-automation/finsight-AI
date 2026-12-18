"""ASGI middleware that releases the task-scoped database session after a response."""

from __future__ import annotations

from typing import Any


class SessionCleanupMiddleware:
    """Remove the current task's DB session after the downstream app returns."""

    def __init__(self, app: Any, session: Any) -> None:
        """Wrap the downstream ASGI app and the scoped session to release."""
        self.app = app
        self.session = session

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        """Run the downstream app, then remove the task's session."""
        try:
            await self.app(scope, receive, send)
        finally:
            remove = getattr(self.session, 'remove', None)
            if remove is not None:
                await remove()
