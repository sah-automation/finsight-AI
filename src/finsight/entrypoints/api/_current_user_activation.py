"""Activation of invited users on first authenticated resolution."""

from __future__ import annotations

import logging
from typing import Any

import finsight.composition.container as container_mod
from finsight.domain.entities.user import UserStatus

from ._shared import _await

logger = logging.getLogger(__name__)


async def _promote_invited_user(user: Any) -> Any:
    """Activate an invited row when its owner first resolves a session.

    Best-effort: activation or its audit entry must never block the caller from
    reaching the application, so every failure returns the original record.
    """
    status = getattr(user, 'status', None)
    status_value = getattr(status, 'value', status)
    if status_value != UserStatus.INVITED.value:
        return user
    try:
        container = container_mod.get_container()
    except Exception:  # noqa: BLE001 - defensive: no container means no promotion
        return user
    repo = getattr(container, 'user_repository', None)
    update_user = getattr(repo, 'update_user', None)
    if not callable(update_user):
        return user
    try:
        updated = await _await(
            update_user(
                getattr(user, 'company_id', None),
                getattr(user, 'id', None),
                status=UserStatus.ACTIVE,
            )
        )
    except Exception as exc:  # noqa: BLE001 - activation is best-effort
        logger.warning('Invitation activation failed: %s', type(exc).__name__)
        return user
    if updated is None:
        return user

    await _audit_activation(container, user)
    return updated


async def _audit_activation(container: Any, user: Any) -> None:
    """Append the activation event without recording values or credentials."""
    audit_log = getattr(container, 'audit_log', None)
    append = getattr(audit_log, 'append', None)
    if not callable(append):
        return
    try:
        await _await(
            append(
                company_id=getattr(user, 'company_id', None),
                action='user.activated',
                actor_type='user',
                actor_id=str(getattr(user, 'id', '')),
                resource_type='user',
                resource_id=str(getattr(user, 'id', '')),
                detail_display_text='Invitation accepted.',
            )
        )
    except Exception as exc:  # noqa: BLE001 - audit must not block sign-in
        logger.warning('Invitation activation audit failed: %s', type(exc).__name__)


__all__ = ['_promote_invited_user']
