"""Audit helper for committed profile changes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ._profile_resolution import _user_id
from ._shared import _await

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.entities.user import User

    from ._profile_ports import _ProfilePorts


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
        )
    )


async def _audit_many(
    ports: _ProfilePorts,
    company_id: CompanyId,
    user: User,
    actions: list[tuple[str, str]],
) -> None:
    """Append several committed changes in order."""
    for action, field in actions:
        await _audit_change(ports, company_id, user, action, field)


def _as_text(value: Any) -> str:
    """Normalize a metadata value without logging it."""
    return str(value) if value is not None else ''
