"""Development-only in-memory adapter for the IdentityDirectory port."""

from __future__ import annotations

import secrets
from dataclasses import replace
from typing import TYPE_CHECKING

from finsight.core.errors import AuthenticationError, ValidationError
from finsight.domain.ports.identity_directory import IdentityDirectory
from finsight.domain.value_objects.email_change_challenge import EmailChangeChallenge
from finsight.domain.value_objects.identity_attributes import IdentityAttributes

from ._identity_validation import (
    CODE_ERROR,
    EMAIL_ERROR,
    _new_code,
    _validate_code,
    _validate_email,
    _validate_name,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from finsight.core.types import CompanyId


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

    def __init__(self, *, users: Mapping[str, IdentityAttributes] | None = None) -> None:
        self._users: dict[str, IdentityAttributes] = dict(
            users if users is not None else _DEVELOPMENT_USERS
        )
        self._pending: dict[str, tuple[str, str]] = {}

    async def get_attributes(self, company_id: CompanyId, identity_id: str) -> IdentityAttributes:
        attributes = self._users.get(identity_id)
        if attributes is None:
            raise AuthenticationError('Authenticated identity is not known.')
        pending = self._pending.get(identity_id)
        return replace(attributes, pending_email=pending[1] if pending else None)

    async def find_identity_id_by_email(self, company_id: CompanyId, email: str) -> str | None:
        normalized = email.strip().lower()
        for identity_id, attributes in self._users.items():
            if attributes.email.lower() == normalized:
                return identity_id
        return None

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
        self._pending[identity_id] = (code, new_email)
        return EmailChangeChallenge(code=code)

    async def verify_email_change(
        self, company_id: CompanyId, identity_id: str, code: str
    ) -> IdentityAttributes:
        _validate_code(code)
        current = await self.get_attributes(company_id, identity_id)
        pending = self._pending.get(identity_id)
        if pending is None or not secrets.compare_digest(pending[0], code.strip()):
            raise ValidationError(CODE_ERROR)
        del self._pending[identity_id]
        updated = replace(current, email=pending[1], pending_email=None)
        self._users[identity_id] = updated
        return updated
