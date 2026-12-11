"""Permanent deletion of inactive users for the users API.

Deleting a row is also a seat and an address: the provider account must go
with it, otherwise re-inviting the same address would find an existing account
and the new row could never be linked to a fresh subject. The provider call
therefore runs first; the row is only removed once the account is gone.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from ._shared import _await
from .user_helpers import ROLE_NAMES, _get_user_provisioning

if TYPE_CHECKING:
    from finsight.core.types import CompanyId, UserId

logger = logging.getLogger(__name__)

_DELETE_DETAIL = 'Unable to delete the user account.'


def _check_delete_eligible(user: Any, current_user_id: UserId) -> None:
    """Only inactive rows can be permanently deleted (issue #485)."""
    identity_id = getattr(user, 'identity_id', None)
    # Production principals carry the Cognito subject, not the row id, so both
    # identifiers have to be compared before the status check.
    is_self = str(getattr(user, 'id', '')) == str(current_user_id) or (
        identity_id is not None and str(identity_id) == str(current_user_id)
    )
    if is_self:
        raise HTTPException(
            status_code=409,
            detail='Cannot delete your own account.',
        )
    user_status = user.status.value if hasattr(user.status, 'value') else str(user.status)
    if user_status != 'inactive':
        raise HTTPException(
            status_code=409,
            detail='Only inactive users can be permanently deleted.',
        )


async def _audit_user_deleted(
    audit_log: Any | None,
    company_id: CompanyId,
    actor_id: UserId,
    user: Any,
) -> None:
    """Record a permanent deletion without storing the address."""
    if audit_log is None:
        return
    role_id = str(user.role)
    try:
        await _await(
            audit_log.append(
                company_id=company_id,
                action='user.deleted',
                actor_type='user',
                actor_id=str(actor_id),
                resource_type='user',
                resource_id=str(user.id),
                details={'role': role_id},
                detail_display_text=f'Deleted {ROLE_NAMES.get(role_id, role_id)} user',
            )
        )
    except Exception as exc:  # noqa: BLE001 - audit must not undo a completed deletion
        logger.warning('Deletion audit failed: %s', type(exc).__name__)


async def _delete_provider_account(user: Any, company_id: CompanyId) -> None:
    """Remove the provider account, never surfacing provider text."""
    provisioning = _get_user_provisioning()
    try:
        await _await(provisioning.delete_user(str(user.email), company_id))
    except Exception as exc:  # provider text can name the account or its state
        logger.warning('Provider account deletion failed: %s', type(exc).__name__)
        raise HTTPException(status_code=502, detail=_DELETE_DETAIL) from exc


__all__ = ['_audit_user_deleted', '_check_delete_eligible', '_delete_provider_account']
