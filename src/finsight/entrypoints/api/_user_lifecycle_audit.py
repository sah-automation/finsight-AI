"""Audit events for user account activation changes.

Deactivating or reactivating a teammate changes whether that person can sign
in, so the audit trail has to record it. The event names the affected row and
its role only: no address and no credential ever reaches the audit table.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ._shared import _await

if TYPE_CHECKING:
    from finsight.core.types import CompanyId, UserId

logger = logging.getLogger(__name__)

_DISPLAY_DETAIL = {
    'user.deactivated': 'Deactivated the user account.',
    'user.reactivated': 'Reactivated the user account.',
}


async def _audit_user_state_change(
    audit_log: Any | None,
    company_id: CompanyId,
    actor_id: UserId,
    action: str,
    user: Any,
) -> None:
    """Record a deactivation or reactivation without storing the address."""
    if audit_log is None:
        return
    try:
        await _await(
            audit_log.append(
                company_id=company_id,
                action=action,
                actor_type='user',
                actor_id=str(actor_id),
                resource_type='user',
                resource_id=str(user.id),
                details={'role': str(user.role)},
                detail_display_text=_DISPLAY_DETAIL.get(action),
            )
        )
    except Exception as exc:  # noqa: BLE001 - the account state change stands
        logger.warning('Account state audit failed: %s', type(exc).__name__)


__all__ = ['_audit_user_state_change']
