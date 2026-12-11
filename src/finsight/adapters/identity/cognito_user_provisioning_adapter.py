"""Cognito admin API adapter implementing the CognitoUserProvisioning port."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from finsight.core.errors import (
    CognitoError,
    InvitationNotResendableError,
    InvitationRecipientNotFoundError,
)
from finsight.core.security.cognito_password import generate_cognito_compliant_password
from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning

if TYPE_CHECKING:
    from finsight.core.types import CompanyId

logger = logging.getLogger(__name__)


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
        temp_pwd = temporary_password or generate_cognito_compliant_password()
        cognito_sub: str | None = None
        try:
            cognito_sub = self._create_cognito_user(email, company_id, temp_pwd, role)
            self._confirm_user(email)
            self._assign_role(email, role)
            return cognito_sub  # noqa: TRY300
        except self._client.exceptions.UsernameExistsException:
            # Existing user: align the group but do not invent an identity.
            # Repair of an unlinked row goes through the operator backfill.
            self._confirm_user(email)
            self._assign_role(email, role)
            return None
        except self._client.exceptions.NotAuthorizedException as exc:
            # User is in FORCE_CHANGE_PASSWORD state (created with temp password).
            # This is the expected state for administrator-created users, so keep
            # the subject obtained from the create response instead of discarding it.
            if 'FORCE_CHANGE_PASSWORD' in str(exc):
                self._assign_role(email, role)
                return cognito_sub
            raise CognitoError(f'Failed to create Cognito user: {exc}') from exc
        except Exception as exc:
            raise CognitoError(f'Failed to create Cognito user: {exc}') from exc

    async def lookup_subject(self, email: str) -> str | None:
        try:
            response = self._client.admin_get_user(
                UserPoolId=self._user_pool_id,
                Username=email,
            )
        except Exception as exc:
            raise CognitoError(f'Failed to look up Cognito user: {exc}') from exc
        return self._read_subject(response.get('UserAttributes'))

    async def resend_invitation(self, email: str) -> str | None:
        try:
            response = self._client.admin_create_user(
                UserPoolId=self._user_pool_id,
                Username=email,
                MessageAction='RESEND',
            )
        except self._client.exceptions.UserNotFoundException as exc:
            raise InvitationRecipientNotFoundError(
                'No provider account exists for the invitation recipient.'
            ) from exc
        except self._client.exceptions.UnsupportedUserStateException as exc:
            raise InvitationNotResendableError(
                'The provider cannot reissue this invitation.'
            ) from exc
        except Exception as exc:
            # Never surface provider text: it can name the account or its state.
            raise CognitoError('Failed to resend the Cognito invitation.') from exc
        user = response.get('User', {})
        return self._read_subject(user.get('Attributes'))

    async def delete_user(self, email: str, company_id: CompanyId) -> bool:
        # Tenant context is carried for the data-access contract; Cognito keys
        # accounts by username, which is the email address in this pool.
        del company_id
        try:
            self._client.admin_delete_user(
                UserPoolId=self._user_pool_id,
                Username=email,
            )
        except self._client.exceptions.UserNotFoundException:
            # Idempotent: a row whose provider account is already gone is fine.
            return False
        except Exception as exc:
            # Never surface provider text: it can name the account or its state.
            raise CognitoError('Failed to delete the Cognito user.') from exc
        return True

    async def disable_user(self, email: str, company_id: CompanyId) -> bool:
        # Tenant context is carried for the data-access contract; Cognito keys
        # accounts by username, which is the email address in this pool.
        del company_id
        try:
            self._client.admin_disable_user(
                UserPoolId=self._user_pool_id,
                Username=email,
            )
        except self._client.exceptions.UserNotFoundException:
            # Idempotent: a row whose provider account is already gone cannot
            # sign in, which is the outcome deactivation asks for.
            return False
        except Exception as exc:
            # Never surface provider text: it can name the account or its state.
            raise CognitoError('Failed to disable the Cognito user.') from exc
        self._revoke_sessions(email)
        return True

    async def enable_user(self, email: str, company_id: CompanyId) -> bool:
        del company_id
        try:
            self._client.admin_enable_user(
                UserPoolId=self._user_pool_id,
                Username=email,
            )
        except self._client.exceptions.UserNotFoundException:
            # There is no account to re-enable, so reactivation cannot restore
            # sign-in. Report it instead of pretending the user is usable.
            return False
        except Exception as exc:
            raise CognitoError('Failed to enable the Cognito user.') from exc
        return True

    async def update_role(
        self,
        email: str,
        company_id: CompanyId,
        role: str,
        *,
        managed_roles: tuple[str, ...] = (),
    ) -> bool:
        del company_id
        try:
            groups = self._role_groups(email)
            self._replace_role_groups(email, role, groups, managed_roles)
            self._write_role_attribute(email, role)
        except self._client.exceptions.UserNotFoundException:
            return False
        except Exception as exc:
            raise CognitoError('Failed to update the Cognito user role.') from exc
        return True

    def _role_groups(self, email: str) -> set[str]:
        """Read the provider groups currently attached to the account."""
        current = self._client.admin_list_groups_for_user(
            UserPoolId=self._user_pool_id,
            Username=email,
        )
        return {
            str(group.get('GroupName'))
            for group in current.get('Groups', [])
            if isinstance(group, dict) and group.get('GroupName')
        }

    def _replace_role_groups(
        self,
        email: str,
        role: str,
        groups: set[str],
        managed_roles: tuple[str, ...],
    ) -> None:
        """Move the account to ``role``, touching only application groups."""
        for stale in groups & (set(managed_roles) - {role}):
            self._client.admin_remove_user_from_group(
                UserPoolId=self._user_pool_id,
                Username=email,
                GroupName=stale,
            )
        if role not in groups:
            self._client.admin_add_user_to_group(
                UserPoolId=self._user_pool_id,
                Username=email,
                GroupName=role,
            )

    def _write_role_attribute(self, email: str, role: str) -> None:
        self._client.admin_update_user_attributes(
            UserPoolId=self._user_pool_id,
            Username=email,
            UserAttributes=[{'Name': 'custom:role', 'Value': role}],
        )

    def _revoke_sessions(self, email: str) -> None:
        """Revoke issued refresh tokens after disabling the account.

        Access tokens stay valid until they expire, so this narrows — but does
        not close — the window in which an already signed-in user can act.
        The disable itself must stand even if the revocation fails.
        """
        try:
            self._client.admin_user_global_sign_out(
                UserPoolId=self._user_pool_id,
                Username=email,
            )
        except Exception as exc:  # noqa: BLE001 - the disable already succeeded
            logger.warning('Provider session revocation failed: %s', type(exc).__name__)

    def _create_cognito_user(
        self, email: str, company_id: CompanyId, temporary_password: str, role: str | None
    ) -> str | None:
        """Create user in Cognito and return the subject from its attributes."""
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
        # The username is the email address in this pool, so it is not an identity.
        # Read the authoritative subject from the created user's attributes.
        user = response.get('User', {})
        return self._read_subject(user.get('Attributes'))

    @staticmethod
    def _read_subject(attributes: Any) -> str | None:
        """Read the Cognito subject from an attribute list."""
        for attribute in attributes or []:
            if isinstance(attribute, dict) and attribute.get('Name') == 'sub':
                value = attribute.get('Value')
                return str(value) if value else None
        return None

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
