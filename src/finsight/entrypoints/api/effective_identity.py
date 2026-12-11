"""Resolve the caller's effective role from their linked user record.

An access token carries the role that was current when it was issued. A
Company Admin role change has to take effect on the next request rather than
when that token happens to expire, so the linked row is consulted on every
authenticated request (config switch guide §5.18: the role check runs on every
request; a cache may only shorten the lookup).

The verified claim remains the fallback whenever no linked record can be read,
and a deactivated row is refused outright so an already-issued token cannot
outlive the provider-side disable.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException

import finsight.composition.container as container_mod

from ._shared import _await

logger = logging.getLogger(__name__)

_INACTIVE_DETAIL = 'Your account is not active. Contact your Company Admin.'


def _status_value(user: Any) -> str:
    status = getattr(user, 'status', None)
    return str(getattr(status, 'value', status) or '').lower()


def _role_value(user: Any) -> str | None:
    role = getattr(user, 'role', None)
    text = str(getattr(role, 'value', role) or '').strip()
    return text or None


async def _load_linked_user(user_id: str | None) -> Any | None:
    """Read the caller's own row by verified identity id, never failing hard."""
    if not user_id:
        return None
    try:
        container = container_mod.get_container()
    except Exception:  # noqa: BLE001 - identity claims still authorize the call
        return None
    repo = getattr(container, 'user_repository', None)
    resolve = getattr(repo, 'resolve_identity', None)
    if not callable(resolve):
        return None
    try:
        return await _await(resolve(user_id))
    except Exception as exc:  # noqa: BLE001 - keep the verified claim on lookup failure
        logger.warning('Effective role lookup failed: %s', type(exc).__name__)
        return None


async def resolve_effective_role(user_id: str | None, claim_role: str | None) -> str | None:
    """Return the role the linked row currently grants for a verified caller.

    Raises ``HTTPException`` 403 when the linked row is inactive, so a
    deactivated user cannot keep using a still-valid access token.
    """
    user = await _load_linked_user(user_id)
    if user is None:
        return claim_role
    ensure_account_active(user)
    return _role_value(user) or claim_role


def ensure_account_active(user: Any) -> None:
    """Refuse a linked row that has been deactivated."""
    if _status_value(user) == 'inactive':
        raise HTTPException(status_code=403, detail=_INACTIVE_DETAIL)


__all__ = ['ensure_account_active', 'resolve_effective_role']
