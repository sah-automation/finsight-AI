"""Cognito admin API adapter implementing the IdentityDirectory port."""

from __future__ import annotations

import secrets
import time
from typing import TYPE_CHECKING, Any

from finsight.core.errors import AuthenticationError, CognitoError, ValidationError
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
    from collections.abc import Callable

    from finsight.core.types import CompanyId
    from finsight.domain.ports.verification_code_sender import VerificationCodeSender

_PENDING_ATTRIBUTE = 'custom:pending_email'
_DIGEST_ATTRIBUTE = 'custom:pending_code_digest'
_EXPIRES_ATTRIBUTE = 'custom:pending_code_expires_at'


class CognitoIdentityDirectory(IdentityDirectory):
    """Identity directory backed by the provider's admin API.

    Configuration, client, clock and code sender are injected by composition;
    this module never reads configuration or the environment directly. Pending
    code state lives in the provider, so a cold Lambda never loses a challenge.
    """

    def __init__(
        self,
        *,
        client: Any,
        user_pool_id: str,
        code_sender: VerificationCodeSender,
        clock: Callable[[], float] | None = None,
        code_ttl_seconds: int = 600,
    ) -> None:
        self._client = client
        self._user_pool_id = user_pool_id
        self._code_ttl_seconds = code_ttl_seconds
        self._code_sender = code_sender
        self._clock: Callable[[], float] = clock or time.time

    def _now(self) -> float:
        return float(self._clock())

    def _get_attributes(self, identity_id: str) -> dict[str, str]:
        try:
            response = self._client.admin_get_user(
                UserPoolId=self._user_pool_id, Username=identity_id
            )
        except Exception as exc:
            raise CognitoError(f'Unable to read identity attributes: {exc}') from exc
        return {item['Name']: item['Value'] for item in response.get('UserAttributes', [])}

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
        challenge = EmailChangeChallenge(code=code, expires_in_seconds=self._code_ttl_seconds)
        # Deliver first: a failed send must not leave an undelivered challenge pending.
        await self._code_sender.send(
            email=new_email, code=challenge.code, expires_in_seconds=challenge.expires_in_seconds
        )
        expires_at = self._now() + self._code_ttl_seconds
        self._update_attributes(
            identity_id,
            {
                _PENDING_ATTRIBUTE: new_email,
                _DIGEST_ATTRIBUTE: _code_digest(code),
                _EXPIRES_ATTRIBUTE: str(expires_at),
            },
        )
        return challenge

    async def verify_email_change(
        self, company_id: CompanyId, identity_id: str, code: str
    ) -> IdentityAttributes:
        _validate_code(code)
        values = self._get_attributes(identity_id)
        stored = values.get(_DIGEST_ATTRIBUTE)
        if not stored or not secrets.compare_digest(stored, _code_digest(code)):
            raise ValidationError(CODE_ERROR)
        try:
            expires_at = float(values.get(_EXPIRES_ATTRIBUTE, '0'))
        except ValueError as exc:
            raise ValidationError(CODE_ERROR) from exc
        if expires_at <= self._now():
            raise ValidationError(CODE_ERROR)
        self._update_attributes(
            identity_id,
            {
                'email': values.get(_PENDING_ATTRIBUTE, ''),
                'email_verified': 'true',
                _PENDING_ATTRIBUTE: '',
                _DIGEST_ATTRIBUTE: '',
                _EXPIRES_ATTRIBUTE: '',
            },
        )
        return await self.get_attributes(company_id, identity_id)
