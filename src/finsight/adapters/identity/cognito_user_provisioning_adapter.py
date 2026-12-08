"""Cognito admin API adapter implementing the CognitoUserProvisioning port."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Any

from finsight.core.errors import CognitoError
from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning

if TYPE_CHECKING:
    from finsight.core.types import CompanyId


class CognitoUserProvisioningAdapter(CognitoUserProvisioning):
    """Cognito user provisioning using the admin API."""

    def __init__(
        self,
        *,
        client: Any,
        user_pool_id: str,
    ) -> None:
        self._client = client
        self._user_pool_id = user_pool_id

    async def create_user(
        self,
        email: str,
        company_id: CompanyId,
        temporary_password: str | None = None,
    ) -> None:
        temp_pwd = temporary_password or secrets.token_urlsafe(16)
        try:
            self._create_cognito_user(email, company_id, temp_pwd)
            self._confirm_user(email)
        except self._client.exceptions.UsernameExistsException:
            # User already exists - ensure they're confirmed (or in FORCE_CHANGE_PASSWORD)
            self._confirm_user(email)
        except self._client.exceptions.NotAuthorizedException as exc:
            # User is in FORCE_CHANGE_PASSWORD state (created with temp password)
            # This is the expected state - they can sign in and change password
            if 'FORCE_CHANGE_PASSWORD' in str(exc):
                return
            raise CognitoError(f'Failed to create Cognito user: {exc}') from exc
        except Exception as exc:
            raise CognitoError(f'Failed to create Cognito user: {exc}') from exc

    def _create_cognito_user(
        self, email: str, company_id: CompanyId, temporary_password: str
    ) -> None:
        self._client.admin_create_user(
            UserPoolId=self._user_pool_id,
            Username=email,
            UserAttributes=[
                {'Name': 'email', 'Value': email},
                {'Name': 'email_verified', 'Value': 'true'},
                {'Name': 'custom:company_id', 'Value': str(company_id)},
            ],
            TemporaryPassword=temporary_password,
            # Do NOT suppress - let Cognito send welcome email with temporary password
        )

    def _confirm_user(self, email: str) -> None:
        self._client.admin_confirm_sign_up(
            UserPoolId=self._user_pool_id,
            Username=email,
        )
