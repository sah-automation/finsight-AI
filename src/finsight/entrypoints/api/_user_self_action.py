"""Guard against actions that would target the caller's own account."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException

if TYPE_CHECKING:
    from finsight.core.types import UserId


def _check_self_action(
    target_user_id: UserId,
    current_user_id: UserId,
    identity_id: str | None = None,
) -> None:
    """Check if action targets self, raise 409 if so.

    Production principals carry the caller's provider subject while the row is
    addressed by its own id. Both identifiers are compared so an admin cannot
    disable the provider account behind their live session.
    """
    is_self = str(target_user_id) == str(current_user_id) or (
        identity_id is not None and str(identity_id) == str(current_user_id)
    )
    if is_self:
        raise HTTPException(
            status_code=409,
            detail='Cannot deactivate your own account.',
        )


__all__ = ['_check_self_action']
