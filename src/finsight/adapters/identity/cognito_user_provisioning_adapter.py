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
        role: str | None = None,
    ) -> str | None:
        temp_pwd = temporary_password or secrets.token_urlsafe(16)
        try:
            cognito_sub = self._create_cognito_user(email, company_id, temp_pwd, role)
            self._confirm_user(email)
            self._assign_role(email, role)
            return cognito_sub  # noqa: TRY300
        except self._client.exceptions.UsernameExistsException:
            # User already exists - ensure they're confirmed and role-aligned.
            self._confirm_user(email)
            self._assign_role(email, role)
            # For existing user, we don't have the sub from create_user.
            # The post-confirmation Lambda or PostAuthentication trigger will link it.
            return None
        except self._client.exceptions.NotAuthorizedException as exc:
            # User is in FORCE_CHANGE_PASSWORD state (created with temp password)
            # This is the expected state - they can sign in and change password.
            if 'FORCE_CHANGE_PASSWORD' in str(exc):
                self._assign_role(email, role)
                return None
            raise CognitoError(f'Failed to create Cognito user: {exc}') from exc
        except Exception as exc:
            raise CognitoError(f'Failed to create Cognito user: {exc}') from exc

    def _create_cognito_user(
        self, email: str, company_id: CompanyId, temporary_password: str, role: str | None
    ) -> str | None:
        """Create user in Cognito and return the Cognito sub (identity ID)."""
        attributes = [
            {'Name': 'email', 'Value': email},
            {'Name': 'email_verified', 'Value': 'true'},
            {'Name': 'custom:company_id', 'Value': str(company_id)},
        ]
        if role:
            attributes.append({'Name': 'custom:role', 'Value': role})
        response = self._client.admin_create_user(
            UserPoolId=self._user_pool_id,
            Username=email,
            UserAttributes=attributes,
            TemporaryPassword=temporary_password,
            # Do NOT suppress - let Cognito send welcome email with temporary password
        )
        # The response contains the created user with Username = Cognito sub
        user = response.get('User', {})
        cognito_sub = user.get('Username')
        return str(cognito_sub) if cognito_sub is not None else None
        # mypy: user.get returns Any, but we know Username is a string from Cognito API

    def _confirm_user(self, email: str) -> None:
        self._client.admin_confirm_sign_up(
            UserPoolId=self._user_pool_id,
            Username=email,
        )

    def _assign_role(self, email: str, role: str | None) -> None:
        if not role:
            return
        # Best-effort alignment: group membership carries role for access-token
        # cognito:groups claims; custom:role is defense in depth for bootstrap.
        try:
            self._client.admin_add_user_to_group(
                UserPoolId=self._user_pool_id,
                Username=email,
                GroupName=role,
            )
        except Exception as exc:
            raise CognitoError(f'Failed to assign Cognito role group: {exc}') from exc
