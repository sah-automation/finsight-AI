"""JWT verification for Cognito access tokens.

In production the backend validates bearer tokens against the Cognito user pool
JWKS endpoint. In development/test the mock identity provider issues opaque
``mock-access-token-<email>-<ts>`` tokens, which are resolved by parsing the
email (``parse_dev_token``). Identity headers (``x-company-id``, ``x-user-id``,
``x-role``) forwarded by the BFF are only a development/test fallback; in
production (token_verification=cognito_jwt) verified claims are authoritative.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Any, cast
from urllib.request import urlopen

from jose import jwt  # type: ignore[import-untyped]
from jose.exceptions import (  # type: ignore[import-untyped]
    ExpiredSignatureError,
    JWTClaimsError,
    JWTError,
)

_JWT_ALGORITHM = 'RS256'
_DEV_TOKEN_PREFIX = 'mock-access-token-'

_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _b64url_decode(value: str) -> bytes:
    padding = '=' * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _jwks_url(region: str, user_pool_id: str) -> str:
    return f'https://cognito-idp.{region}.amazonaws.com/{user_pool_id}/.well-known/jwks.json'


def _fetch_jwks(region: str, user_pool_id: str) -> dict[str, Any]:
    url = _jwks_url(region, user_pool_id)
    with urlopen(url, timeout=10) as response:  # noqa: S310 — URL built from trusted config
        return cast('dict[str, Any]', json.loads(response.read().decode('utf-8')))


def _get_jwks(region: str, user_pool_id: str, ttl_seconds: int) -> dict[str, Any]:
    now = time.time()
    cache_key = f'{region}:{user_pool_id}'
    cached = _JWKS_CACHE.get(cache_key)
    if cached is not None:
        fetched_at, jwks = cached
        if now - fetched_at < ttl_seconds:
            return jwks
    jwks = _fetch_jwks(region, user_pool_id)
    _JWKS_CACHE[cache_key] = (now, jwks)
    return jwks


def _find_signing_key(jwks: dict[str, Any], kid: str) -> dict[str, Any] | None:
    for key in jwks.get('keys', []):
        if key.get('kid') == kid:
            return cast('dict[str, Any]', key)
    return None


def _resolve_signing_key(auth: Any, kid: str) -> dict[str, Any]:
    """Fetch JWKS and return the signing key for the given kid."""
    region = str(auth.region)
    user_pool_id = str(auth.user_pool_id)
    ttl = int(getattr(auth, 'jwks_cache_ttl_seconds', 3600) or 3600)
    jwks = _get_jwks(region, user_pool_id, ttl)
    signing_key = _find_signing_key(jwks, kid)
    if signing_key is None:
        raise ValueError(f'No signing key found for kid {kid!r}.')
    return signing_key


def _decode_and_validate_token(
    token: str, signing_key: dict[str, Any], auth: Any
) -> dict[str, Any]:
    """Decode and verify a Cognito access token, returning its claims.

    Cognito access tokens carry ``client_id`` and ``token_use="access"`` but
    have **no** ``aud`` claim, so the client binding is checked explicitly
    rather than relying on audience validation alone.
    """
    client_id = str(auth.client_id)
    region = str(auth.region)
    user_pool_id = str(auth.user_pool_id)
    issuer = f'https://cognito-idp.{region}.amazonaws.com/{user_pool_id}'
    skew = int(getattr(auth, 'token_verification_clock_skew_seconds', 60) or 60)

    try:
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=[_JWT_ALGORITHM],
            audience=client_id,
            issuer=issuer,
            options={
                'verify_signature': True,
                'verify_exp': True,
                'verify_iss': True,
                'verify_aud': True,
                'verify_sub': True,
                'leeway': skew,
            },
        )
    except ExpiredSignatureError as exc:
        raise ValueError('Token has expired.') from exc
    except JWTClaimsError as exc:
        raise ValueError(f'Token claims invalid: {exc}') from exc
    except JWTError as exc:
        raise ValueError(f'Token verification failed: {exc}') from exc

    if claims.get('token_use') != 'access':
        raise ValueError('Token is not an access token.')

    # Access tokens identify the app client with ``client_id`` (not ``aud``).
    if str(claims.get('client_id') or '') != client_id:
        raise ValueError('Token was not issued for this client.')

    return cast('dict[str, Any]', claims)


def verify_cognito_access_token(
    token: str,
    *,
    auth: Any,
) -> dict[str, Any]:
    """Verify a Cognito access token and return its claims.

    Raises ``ValueError`` on any verification failure.
    """
    header = jwt.get_unverified_header(token)
    kid = header.get('kid')
    if not kid:
        raise ValueError('Token header missing kid.')
    signing_key = _resolve_signing_key(auth, kid)
    return _decode_and_validate_token(token, signing_key, auth)


def parse_dev_token(token: str) -> str | None:
    """Extract the email from a mock development access token.

    Mock tokens have the form ``mock-access-token-<email>-<timestamp>``.
    Returns ``None`` when the token does not match the mock format.
    """
    if not token.startswith(_DEV_TOKEN_PREFIX):
        return None
    rest = token[len(_DEV_TOKEN_PREFIX) :]
    last_dash = rest.rfind('-')
    if last_dash <= 0:
        return None
    timestamp = rest[last_dash + 1 :]
    if not timestamp.isdigit():
        return None
    return rest[:last_dash] or None


def identity_from_claims(claims: dict[str, Any]) -> dict[str, str]:
    """Extract company_id / user_id / role from verified Cognito claims.

    Identity is the Cognito subject (sub); email is not a verified identity id
    and must not be used as a fallback for token-based identity resolution.
    """
    company_id = (
        claims.get('custom:company_id') or claims.get('company_id') or claims.get('companyId')
    )
    user_id = claims.get('sub') or claims.get('user_id') or claims.get('userId')
    groups = claims.get('cognito:groups') or claims.get('groups')
    if isinstance(groups, (list, tuple, set)) and groups:
        role = str(next(iter(groups)))
    else:
        role = claims.get('custom:role') or claims.get('role') or ''
    return {
        'company_id': str(company_id or ''),
        'user_id': str(user_id or ''),
        'role': str(role),
    }


def identity_from_dev_email(email: str) -> dict[str, str]:
    """Development-only identity from email.

    The development identity directory is single-tenant: every developer signs
    into the same company. Role and company id come from the session headers
    forwarded by the BFF, which are populated during sign-in from the mock
    current-user client. This helper returns sensible defaults when headers are
    absent.
    """
    return {
        'company_id': '',
        'user_id': email,
        'role': '',
    }
