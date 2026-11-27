"""Cognito admin API adapter implementing the IdentityDirectory port."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Any

from finsight.core.errors import AuthenticationError, CognitoError, ValidationError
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
    from finsight.core.types import CompanyId

_PENDING_ATTRIBUTE = 'custom:pending_email'


class CognitoIdentityDirectory(IdentityDirectory):
    """Identity directory backed by the provider's admin API.

    Configuration and the provider client are injected by composition; this
    module never reads configuration or the environment directly. The code
    itself stays local to the adapter and is never written to the provider.
    """

    def __init__(self, *, client: Any, user_pool_id: str, code_ttl_seconds: int = 600) -> None:
        self._client = client
        self._user_pool_id = user_pool_id
        self._code_ttl_seconds = code_ttl_seconds
        self._codes: dict[str, tuple[str, str]] = {}

    def _get_attributes(self, identity_id: str) -> dict[str, str]:
        try:
            response = self._client.admin_get_user(
                UserPoolId=self._user_pool_id, Username=identity_id
            )
        except Exception as exc:
            raise CognitoError(f'Unable to read identity attributes: {exc}') from exc
        return {item['Name']: item['Value'] for item in response.get('Attributes', [])}

    def _update_attributes(self, identity_id: str, attributes: dict[str, str]) -> None:
        items = [{'Name': name, 'Value': value} for name, value in attributes.items()]
        try:
            self._client.admin_update_user_attributes(
                UserPoolId=self._user_pool_id,
                Username=identity_id,
                UserAttributes=items,
            )
        except Exception as exc:
            raise CognitoError(f'Unable to update identity attributes: {exc}') from exc

    async def get_attributes(self, company_id: CompanyId, identity_id: str) -> IdentityAttributes:
        values = self._get_attributes(identity_id)
        if not values.get('email'):
            raise AuthenticationError('Authenticated identity is not known.')
        return IdentityAttributes(
            identity_id=values.get('sub', identity_id),
            email=values['email'],
            name=values.get('name', ''),
            pending_email=values.get(_PENDING_ATTRIBUTE) or None,
        )

    async def find_identity_id_by_email(self, company_id: CompanyId, email: str) -> str | None:
        normalized = _validate_email(email)
        try:
            response = self._client.list_users(
                UserPoolId=self._user_pool_id, Filter=f'email="{normalized}"'
            )
        except Exception as exc:
            raise CognitoError(f'Unable to search identities: {exc}') from exc
        for user in response.get('Users', []):
            values = {item['Name']: item['Value'] for item in user.get('Attributes', [])}
            if values.get('email', '').lower() == normalized.lower():
                return values.get('sub')
        return None

    async def set_name(
        self, company_id: CompanyId, identity_id: str, name: str
    ) -> IdentityAttributes:
        self._update_attributes(identity_id, {'name': _validate_name(name)})
        return await self.get_attributes(company_id, identity_id)

    async def request_email_change(
        self, company_id: CompanyId, identity_id: str, email: str
    ) -> EmailChangeChallenge:
        new_email = _validate_email(email)
        current = await self.get_attributes(company_id, identity_id)
        if new_email.lower() == current.email.lower():
            raise ValidationError(EMAIL_ERROR)
        code = _new_code()
        self._codes[identity_id] = (code, new_email)
        self._update_attributes(identity_id, {_PENDING_ATTRIBUTE: new_email})
        return EmailChangeChallenge(code=code, expires_in_seconds=self._code_ttl_seconds)

    async def verify_email_change(
        self, company_id: CompanyId, identity_id: str, code: str
    ) -> IdentityAttributes:
        _validate_code(code)
        pending = self._codes.get(identity_id)
        if pending is None or not secrets.compare_digest(pending[0], code.strip()):
            raise ValidationError(CODE_ERROR)
        self._update_attributes(
            identity_id,
            {
                'email': pending[1],
                'email_verified': 'true',
                _PENDING_ATTRIBUTE: '',
            },
        )
        del self._codes[identity_id]
        return await self.get_attributes(company_id, identity_id)
