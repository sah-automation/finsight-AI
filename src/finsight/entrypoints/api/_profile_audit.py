"""Audit helper for committed profile changes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from finsight.domain.value_objects.audit_log_entry import (
    actor_display_fallback,
    resource_display_fallback,
)

from ._profile_resolution import _user_id
from ._shared import _await

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.entities.user import User

    from ._profile_ports import _ProfilePorts


_DISPLAY_DETAIL = {
    'user.name_changed': 'Name changed.',
    'user.email_changed': 'Email changed.',
    'user.photo_changed': 'Profile photo changed.',
    'user.photo_removed': 'Profile photo removed.',
    'company.name_changed': 'Company name changed.',
}


async def _audit_change(
    ports: _ProfilePorts,
    company_id: CompanyId,
    user: User,
    action: str,
    field: str,
) -> None:
    """Append a `user.*` event without recording values or secrets."""
    await _await(
        ports.audit_log.append(
            company_id,
            action=action,
            actor_id=_user_id(user),
            user_id=_user_id(user),
            resource_type='user',
            resource_id=_user_id(user),
            details={'field': field},
            actor_display_name=user.name or actor_display_fallback(_user_id(user)),
            resource_display_text=user.email or resource_display_fallback('user'),
            detail_display_text=_DISPLAY_DETAIL.get(action),
        )
    )


async def _audit_company_change(
    ports: _ProfilePorts,
    company_id: CompanyId,
    user: User,
    company_name: str,
) -> None:
    """Append one company rename event without recording the old name."""
    await _await(
        ports.audit_log.append(
            company_id,
            action='company.name_changed',
            actor_id=_user_id(user),
            user_id=_user_id(user),
            resource_type='company',
            resource_id=str(company_id),
            details={'field': 'company_name'},
            actor_display_name=user.name or actor_display_fallback(_user_id(user)),
            resource_display_text=company_name or resource_display_fallback('company'),
            detail_display_text=_DISPLAY_DETAIL['company.name_changed'],
        )
    )


def _as_text(value: Any) -> str:
    """Normalize a metadata value without logging it."""
    return str(value) if value is not None else ''
