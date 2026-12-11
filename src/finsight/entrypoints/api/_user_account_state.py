"""Provider account state changes for the users API.

Deactivating a row is not the same as blocking sign-in: the identity provider
keeps issuing sessions until its account is disabled. Reactivation has to
reverse that, and a role change has to move the provider group/attribute so a
refreshed token agrees with the row. This module keeps those provider calls out
of the router and never surfaces provider text to the caller.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException

from ._shared import _await
from .user_helpers import _get_user_provisioning

if TYPE_CHECKING:
    from finsight.core.types import CompanyId

logger = logging.getLogger(__name__)

_DEACTIVATE_DETAIL = 'Unable to deactivate the user account.'
_REACTIVATE_DETAIL = 'Unable to reactivate the user account.'


def _account_id(user: Any) -> str:
    """Return a non-identifying label for logs (never the email)."""
    return str(getattr(user, 'id', 'unknown'))


async def _disable_provider_account(user: Any, company_id: CompanyId) -> None:
    """Block the provider account, failing loudly when the provider errors."""
    try:
        provisioning = _get_user_provisioning()
        disabled = await _await(provisioning.disable_user(str(user.email), company_id))
    except Exception as exc:  # every provider failure is a 502
        logger.warning('Provider account disable failed: %s', type(exc).__name__)
        raise HTTPException(status_code=502, detail=_DEACTIVATE_DETAIL) from exc
    if not disabled:
        # No provider account exists, so there is no sign-in path left to block.
        logger.info('No provider account to disable for user %s', _account_id(user))


async def _enable_provider_account(user: Any, company_id: CompanyId) -> None:
    """Restore provider sign-in, refusing to report success when it cannot."""
    try:
        provisioning = _get_user_provisioning()
        enabled = await _await(provisioning.enable_user(str(user.email), company_id))
    except Exception as exc:
        logger.warning('Provider account enable failed: %s', type(exc).__name__)
        raise HTTPException(status_code=502, detail=_REACTIVATE_DETAIL) from exc
    if not enabled:
        # A missing provider account cannot be re-enabled; the row must stay
        # inactive rather than showing a user who still cannot sign in.
        logger.warning('No provider account to enable for user %s', _account_id(user))
        raise HTTPException(status_code=502, detail=_REACTIVATE_DETAIL)


async def _sync_provider_role(
    user: Any,
    company_id: CompanyId,
    managed_roles: tuple[str, ...],
    *,
    email: str | None = None,
) -> None:
    """Align the provider role group after a role change.

    Best-effort: the linked row is the authority for authorization, so a
    provider hiccup must not undo a role change the Company Admin confirmed.
    The mismatch is recorded for operators instead.
    """
    # The provider account is keyed by its original sign-in address, which a
    # row-level email edit does not move.
    address = email or str(user.email)
    try:
        provisioning = _get_user_provisioning()
        updated = await _await(
            provisioning.update_role(
                address,
                company_id,
                str(user.role),
                managed_roles=managed_roles,
            )
        )
    except Exception as exc:  # noqa: BLE001 - the row already carries the new role
        logger.warning('Provider role sync failed: %s', type(exc).__name__)
        return
    if not updated:
        logger.warning('No provider account to update the role for user %s', _account_id(user))


__all__ = [
    '_disable_provider_account',
    '_enable_provider_account',
    '_sync_provider_role',
]
