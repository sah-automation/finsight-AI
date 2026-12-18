"""ASGI middleware that releases the task-scoped database session after a response."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from starlette.middleware.base import BaseHTTPMiddleware

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response


class SessionCleanupMiddleware(BaseHTTPMiddleware):
    """Remove the current task's DB session after the downstream app returns."""

    def __init__(self, app: Any, session: Any) -> None:
        """Wrap the downstream ASGI app and the scoped session to release."""
        super().__init__(app)
        self.session = session

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        """Run the downstream app, then remove the task's session."""
        try:
            response = await call_next(request)
        finally:
            remove = getattr(self.session, 'remove', None)
            if remove is not None:
                await remove()
        return cast('Response', response)
