"""Port for provisioning users in Cognito during onboarding."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from finsight.core.types import CompanyId


class CognitoUserProvisioning(ABC):
    """Provision users in the identity provider during onboarding."""

    @abstractmethod
    async def create_user(
        self,
        email: str,
        company_id: CompanyId,
        temporary_password: str | None = None,
        role: str | None = None,
    ) -> str | None:
        # Returns the Cognito sub (identity ID) of the created user, or None if not available.
        """Create a user in Cognito.

        Args:
            email: User's email address (used as username).
            company_id: Company ID to store as custom attribute.
            temporary_password: Optional temporary password. If not provided,
                a secure random one will be generated.
            role: Optional company role to align as Cognito group/custom attribute.

        Returns:
            The Cognito identity ID (sub) of the created user, or None if not available.

        Raises:
            Exception: If user creation fails (caller should handle).
        """
        raise NotImplementedError

    @abstractmethod
    async def lookup_subject(self, email: str) -> str | None:
        """Return the Cognito subject (sub) for an existing user.

        The email is used only as the Cognito username lookup key in a pool
        configured with email as the username. The returned identity is always
        the ``sub`` attribute, never the username.

        Returns:
            The Cognito subject, or None when the user has no subject attribute.

        Raises:
            CognitoError: If the directory lookup fails.
        """
        raise NotImplementedError

    @abstractmethod
    async def resend_invitation(self, email: str) -> str | None:
        """Ask the provider to reissue the sign-in invitation for a user.

        The invitation message, including the credential, is delivered by the
        provider; the application never sends or stores it.

        Returns:
            The Cognito subject (sub) when the provider returns one.

        Raises:
            InvitationRecipientNotFoundError: The provider has no such account.
            InvitationNotResendableError: The account can no longer be invited.
            CognitoError: Any other provider failure.
        """
        raise NotImplementedError

    @abstractmethod
    async def delete_user(self, email: str, company_id: CompanyId) -> bool:
        """Permanently remove the provider account for an address.

        Used when an operator deletes an inactive user, so the seat is freed
        and the same address can be invited again. Must be idempotent: an
        account that is already gone is not an error.

        Args:
            email: The address that is also the provider username.
            company_id: Tenant context required of every data-access method;
                the provider itself keys accounts by username.

        Returns:
            True when an account was removed, False when none existed.

        Raises:
            CognitoError: If the provider rejects the deletion.
        """
        raise NotImplementedError

    @abstractmethod
    async def disable_user(self, email: str, company_id: CompanyId) -> bool:
        """Block the provider account from signing in.

        Used when a Company Admin deactivates a user: the row alone is not
        enough because the provider would keep issuing sessions. Sessions that
        were already issued are revoked where the provider supports it. Must be
        idempotent: an account that is already gone is not an error.

        Args:
            email: The address that is also the provider username.
            company_id: Tenant context required of every data-access method.

        Returns:
            True when an account was disabled, False when none existed.

        Raises:
            CognitoError: If the provider rejects the request.
        """
        raise NotImplementedError

    @abstractmethod
    async def enable_user(self, email: str, company_id: CompanyId) -> bool:
        """Allow a previously disabled provider account to sign in again.

        Used when a Company Admin reactivates a user.

        Args:
            email: The address that is also the provider username.
            company_id: Tenant context required of every data-access method.

        Returns:
            True when an account was enabled, False when none existed (a
            missing account cannot be restored by enabling it).

        Raises:
            CognitoError: If the provider rejects the request.
        """
        raise NotImplementedError

    @abstractmethod
    async def update_role(
        self,
        email: str,
        company_id: CompanyId,
        role: str,
        *,
        managed_roles: tuple[str, ...] = (),
    ) -> bool:
        """Align the provider role with the application role.

        Roles map to provider groups: the access token carries the first group
        as ``cognito:groups`` and ``custom:role`` mirrors it for bootstrap.
        Only groups named in ``managed_roles`` are removed, so unrelated group
        membership survives.

        Args:
            email: The address that is also the provider username.
            company_id: Tenant context required of every data-access method.
            role: The application role the account must carry.
            managed_roles: Every application role group this deployment owns.

        Returns:
            True when the account was updated, False when none existed.

        Raises:
            CognitoError: If the provider rejects the request.
        """
        raise NotImplementedError
