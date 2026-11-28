"""Development-only in-memory adapter for the IdentityDirectory port."""

from __future__ import annotations

import secrets
import time
from dataclasses import replace
from typing import TYPE_CHECKING

from finsight.core.errors import AuthenticationError, ValidationError
from finsight.domain.ports.identity_directory import IdentityDirectory
from finsight.domain.value_objects.email_change_challenge import EmailChangeChallenge
from finsight.domain.value_objects.identity_attributes import IdentityAttributes

from ._identity_validation import (
    CODE_ERROR,
    EMAIL_ERROR,
    _code_digest,
    _new_code,
    _validate_code,
    _validate_email,
    _validate_name,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from finsight.core.types import CompanyId
    from finsight.domain.ports.verification_code_sender import VerificationCodeSender


_DEVELOPMENT_USERS: dict[str, IdentityAttributes] = {
    'admin@testcompany.com': IdentityAttributes(
        identity_id='admin@testcompany.com',
        email='admin@testcompany.com',
        name='Priya Nair',
    ),
    'user@testcompany.com': IdentityAttributes(
        identity_id='user@testcompany.com',
        email='user@testcompany.com',
        name='Daniel Okoye',
    ),
    'restricted@testcompany.com': IdentityAttributes(
        identity_id='restricted@testcompany.com',
        email='restricted@testcompany.com',
        name='Rohan Mehta',
    ),
}


class DevelopmentIdentityDirectory(IdentityDirectory):
    """Local identity directory used only when no real user pool is available.

    This adapter is single-tenant by construction: the development environment
    has one company, so a company id is accepted but does not partition the
    seeded identities.
    """

    def __init__(
        self,
        *,
        users: Mapping[str, IdentityAttributes] | None = None,
        code_sender: VerificationCodeSender,
        clock: Callable[[], float] | None = None,
        code_ttl_seconds: int = 600,
    ) -> None:
        self._users: dict[str, IdentityAttributes] = dict(
            users if users is not None else _DEVELOPMENT_USERS
        )
        self._code_sender = code_sender
        self._clock: Callable[[], float] = clock or time.time
        self._code_ttl_seconds = code_ttl_seconds
        self._pending: dict[str, tuple[str, str, str, float]] = {}

    def _now(self) -> float:
        return float(self._clock())

    async def get_attributes(self, company_id: CompanyId, identity_id: str) -> IdentityAttributes:
        attributes = self._users.get(identity_id)
        if attributes is None:
            raise AuthenticationError('Authenticated identity is not known.')
        pending = self._pending.get(identity_id)
        return replace(attributes, pending_email=pending[1] if pending else None)

    async def set_name(
        self, company_id: CompanyId, identity_id: str, name: str
    ) -> IdentityAttributes:
        current = await self.get_attributes(company_id, identity_id)
        updated = replace(current, name=_validate_name(name), pending_email=None)
        self._users[identity_id] = updated
        return updated

    async def request_email_change(
        self, company_id: CompanyId, identity_id: str, email: str
    ) -> EmailChangeChallenge:
        new_email = _validate_email(email)
        current = await self.get_attributes(company_id, identity_id)
        if new_email.lower() == current.email.lower():
            raise ValidationError(EMAIL_ERROR)
        code = _new_code()
        expires_at = self._now() + self._code_ttl_seconds
        self._pending[identity_id] = (code, new_email, _code_digest(code), expires_at)
        challenge = EmailChangeChallenge(code=code, expires_in_seconds=self._code_ttl_seconds)
        await self._code_sender.send(
            email=new_email, code=challenge.code, expires_in_seconds=challenge.expires_in_seconds
        )
        return challenge

    async def verify_email_change(
        self, company_id: CompanyId, identity_id: str, code: str
    ) -> IdentityAttributes:
        _validate_code(code)
        current = await self.get_attributes(company_id, identity_id)
        pending = self._pending.get(identity_id)
        if pending is None or pending[3] <= self._now():
            raise ValidationError(CODE_ERROR)
        if not secrets.compare_digest(pending[2], _code_digest(code)):
            raise ValidationError(CODE_ERROR)
        del self._pending[identity_id]
        updated = replace(current, email=pending[1], pending_email=None)
        self._users[identity_id] = updated
        return updated
