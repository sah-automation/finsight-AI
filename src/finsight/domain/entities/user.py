"""User entity - pure domain object, no I/O."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime

    from finsight.core.types import CompanyId, Role, UserId


class MfaStatus(StrEnum):
    """MFA status for a user."""

    ENABLED = 'enabled'
    REQUIRED_NOT_SETUP = 'required_not_setup'
    NOT_SET_UP = 'not_set_up'


class UserStatus(StrEnum):
    """User account status."""

    ACTIVE = 'active'
    INVITED = 'invited'
    INACTIVE = 'inactive'


@dataclass(frozen=True)
class User:
    """A user belonging to (exactly) one company."""

    id: UserId
    company_id: CompanyId
    email: str
    role: Role
    mfa_status: MfaStatus = MfaStatus.NOT_SET_UP
    status: UserStatus = UserStatus.INVITED
    identity_id: str | None = None
    name: str = ''
    photo_key: str | None = None
    last_active: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
