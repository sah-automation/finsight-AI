"""Provider-backed invitation delivery for the users API.

The provider owns the invitation email and the credential. This module keeps
the provider calls, identity linking and rollback out of the router so the
endpoints stay a short orchestration layer.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from finsight.core.errors import (
    CognitoError,
    InvitationNotResendableError,
    InvitationRecipientNotFoundError,
)
from finsight.core.security.cognito_password import generate_cognito_compliant_password

from ._shared import _await
from .user_helpers import ROLE_NAMES, _get_user_provisioning

if TYPE_CHECKING:
    from finsight.core.types import CompanyId, UserId
    from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning
    from finsight.domain.ports.user_repository import UserRepository

logger = logging.getLogger(__name__)

_INVITED_DETAIL = 'Can only resend invitation for users with invited status.'
_DELIVERY_DETAIL = 'Unable to deliver the invitation.'


async def _audit_user_invited(
    audit_log: Any | None,
    company_id: CompanyId,
    actor_id: UserId,
    user: Any,
) -> None:
    """Record an invitation without storing the address or any credential."""
    if audit_log is None:
        return
    role_id = str(user.role)
    try:
        await _await(
            audit_log.append(
                company_id=company_id,
                action='user.invited',
                actor_type='user',
                actor_id=str(actor_id),
                resource_type='user',
                resource_id=str(user.id),
                details={'role': role_id},
                detail_display_text=f'Invited as {ROLE_NAMES.get(role_id, role_id)}',
            )
        )
    except Exception as exc:  # noqa: BLE001 - audit must not undo a delivered invitation
        logger.warning('Invitation audit failed: %s', type(exc).__name__)


async def _link_provider_identity(
    user_repo: UserRepository,
    company_id: CompanyId,
    user: Any,
    subject: str,
) -> Any:
    """Attach a verified subject to an invited row without overwriting one."""
    if getattr(user, 'identity_id', None) == subject:
        return user
    repair = getattr(user_repo, 'repair_identity_link', None)
    if callable(repair):
        repaired = await _await(repair(company_id, user.id, subject))
        if repaired is not None:
            return repaired
    linked = await _await(user_repo.link_identity(company_id, user.id, subject))
    return linked or user


async def _safe_permanent_delete(
    user_repo: UserRepository,
    company_id: CompanyId,
    user_id: UserId,
) -> None:
    """Remove a half-created row after a delivery failure, never masking it."""
    try:
        await _await(user_repo.permanently_delete_user(company_id, user_id))
    except Exception as exc:  # noqa: BLE001 - original delivery failure is the response
        logger.warning('Invitation rollback failed: %s', type(exc).__name__)


async def _resolve_provisioned_subject(
    provisioning: CognitoUserProvisioning,
    email: str,
) -> str:
    """Return the provider subject, resolving an existing account when needed."""
    subject = await _await(provisioning.lookup_subject(email))
    if subject is None:
        raise CognitoError('The provider did not return an identity for the invitation.')
    return subject  # type: ignore[no-any-return]  # guard above ensures str


async def _deliver_invitation(
    user_repo: UserRepository,
    company_id: CompanyId,
    user: Any,
) -> Any:
    """Create the provider account, link its subject, and roll back on failure."""
    provisioning = _get_user_provisioning()
    try:
        subject = await _await(
            provisioning.create_user(
                email=str(user.email),
                company_id=company_id,
                temporary_password=generate_cognito_compliant_password(),
                role=str(user.role),
            )
        )
        if subject is None:
            subject = await _resolve_provisioned_subject(provisioning, str(user.email))
        return await _link_provider_identity(user_repo, company_id, user, subject)
    except Exception as exc:  # every provider failure is a 502
        logger.warning('Invitation delivery failed: %s', type(exc).__name__)
        await _safe_permanent_delete(user_repo, company_id, user.id)
        raise HTTPException(status_code=502, detail=_DELIVERY_DETAIL) from exc


async def _repair_invitation(
    user_repo: UserRepository,
    company_id: CompanyId,
    existing: Any,
) -> Any:
    """Recreate a missing provider account and reissue its invitation."""
    provisioning = _get_user_provisioning()
    try:
        subject = await _await(
            provisioning.create_user(
                email=str(existing.email),
                company_id=company_id,
                temporary_password=generate_cognito_compliant_password(),
                role=str(existing.role),
            )
        )
        if subject is None:
            subject = await _resolve_provisioned_subject(provisioning, str(existing.email))
        return await _link_provider_identity(user_repo, company_id, existing, subject)
    except Exception as exc:  # any repair failure is a 502
        logger.warning('Invitation resend failed: %s', type(exc).__name__)
        raise HTTPException(status_code=502, detail=_DELIVERY_DETAIL) from exc


async def _resend_invitation(
    user_repo: UserRepository,
    company_id: CompanyId,
    existing: Any,
) -> Any:
    """Ask the provider to reissue an invitation, repairing missing accounts."""
    provisioning = _get_user_provisioning()
    try:
        subject = await _await(provisioning.resend_invitation(str(existing.email)))
    except InvitationRecipientNotFoundError:
        return await _repair_invitation(user_repo, company_id, existing)
    except InvitationNotResendableError as exc:
        raise HTTPException(status_code=409, detail=_INVITED_DETAIL) from exc
    except Exception as exc:  # provider text never reaches the caller
        logger.warning('Invitation resend failed: %s', type(exc).__name__)
        raise HTTPException(status_code=502, detail=_DELIVERY_DETAIL) from exc
    if subject is not None:
        return await _link_provider_identity(user_repo, company_id, existing, subject)
    return existing


__all__ = [
    '_audit_user_invited',
    '_deliver_invitation',
    '_resend_invitation',
]
