"""Authentication middleware for the FinSight API.

Resolves the authenticated caller's identity from the bearer token and makes it
available on ``request.state`` so that ``extract_identity`` (used by every
authenticated dependency) can read it.

Two verification paths:

* **Production/staging** — verifies the Cognito access token's RS256 signature
  against the user pool JWKS endpoint, then validates ``exp``, ``iss``,
  ``token_use`` and ``client_id``. Claims are mapped to ``company_id`` /
  ``user_id`` / ``role``.
* **Development/test** — mock tokens (``mock-access-token-<email>-<ts>``) are
  not cryptographically verifiable. Identity is instead supplied by the BFF via
  ``x-company-id`` / ``x-user-id`` / ``x-role`` headers, which ``extract_identity``
  already reads. This middleware never blocks on a mock token.

Requests without an ``Authorization`` header pass through unchanged.
"""

from __future__ import annotations

from typing import Any, cast

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from finsight.core.config import get_config
from finsight.core.errors import ConfigError
from finsight.core.security.jwt_verifier import (
    identity_from_claims,
    identity_from_dev_email,
    parse_dev_token,
    verify_cognito_access_token,
)

_AUTHORIZATION_HEADER = 'authorization'
_BEARER_PREFIX = 'Bearer '

# Paths that are publicly accessible and don't require authentication
_PUBLIC_PATHS = {
    '/health',
    '/ready',
}


def _environment(config: Any) -> str:
    app = getattr(config, 'app', None)
    return str(getattr(app, 'environment', ''))


def _token_verification_switch(config: Any) -> str:
    switches = getattr(config, 'switches', None)
    if switches is None:
        return 'none'
    return str(getattr(switches, 'token_verification', 'none'))


def _is_cognito_jwt_verification(config: Any) -> bool:
    return _token_verification_switch(config) == 'cognito_jwt'


def _bearer_token(request: Any) -> str | None:
    authorization = request.headers.get(_AUTHORIZATION_HEADER)
    if not authorization or not authorization.startswith(_BEARER_PREFIX):
        return None
    return cast('str', authorization[len(_BEARER_PREFIX) :])


def _set_identity_state(request: Any, identity: dict[str, str]) -> None:
    state = getattr(request, 'state', None)
    if state is None:
        return
    if identity.get('company_id'):
        state.company_id = identity['company_id']
    if identity.get('user_id'):
        state.user_id = identity['user_id']
    if identity.get('role'):
        state.role = identity['role']


def _resolve_production_identity(request: Any, token: str, auth: Any) -> Response | None:
    """Verify a production Cognito JWT and set identity state.

    Returns an error response on failure, or ``None`` on success.
    """
    if auth is None:
        return JSONResponse(
            {'detail': 'Authentication is not configured.'},
            status_code=500,
        )
    try:
        claims = verify_cognito_access_token(token, auth=auth)
        _set_identity_state(request, identity_from_claims(claims))
    except ValueError:
        return JSONResponse(
            {'detail': 'Authentication failed.'},
            status_code=401,
        )
    return None


def _resolve_development_identity(request: Any, token: str) -> None:
    """Parse a mock dev access credential and set user_id state for audit.

    Identity (company_id/role) comes from BFF-forwarded headers, not from the
    mock access credential, so this only populates user_id when not already set.
    """
    email = parse_dev_token(token)
    if email is not None:
        identity = identity_from_dev_email(email)
        state = getattr(request, 'state', None)
        if state is not None and not hasattr(state, 'user_id'):
            state.user_id = identity['user_id']


class AuthMiddleware(BaseHTTPMiddleware):
    """Resolve caller identity from the bearer token (production) or pass
    through to header-based identity (development/test)."""

    async def dispatch(self, request: Any, call_next: Any) -> Response:
        # Skip authentication for public endpoints
        if request.url.path in _PUBLIC_PATHS:
            return cast('Response', await call_next(request))

        token = _bearer_token(request)
        if token is not None:
            try:
                config = get_config()
            except ConfigError:
                config = None

            if config is not None and _is_cognito_jwt_verification(config):
                auth = getattr(config, 'auth', None)
                error_response = _resolve_production_identity(request, token, auth)
                if error_response is not None:
                    return error_response
            else:
                _resolve_development_identity(request, token)

        return cast('Response', await call_next(request))
