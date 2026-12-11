"""Port for user data access."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime

    from finsight.core.types import CompanyId, Role, UserId
    from finsight.domain.entities.user import User, UserStatus


class UserRepository(ABC):
    """Interface for storing and retrieving users."""

    @abstractmethod
    async def create_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
        email: str,
        role: Role,
    ) -> User:
        """Create a new user in the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def get_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Get a user by ID within the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def get_user_by_email(
        self,
        company_id: CompanyId,
        email: str,
    ) -> User | None:
        """Get a user by email within the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def get_user_by_identity_id(
        self,
        company_id: CompanyId,
        identity_id: str,
    ) -> User | None:
        """Get a user by Cognito identity ID within the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def resolve_identity(self, identity_id: str) -> User | None:
        """Resolve a user by verified identity id.

        Used only for session bootstrap when a verified token carries an identity
        (sub) but no company/role claims. Returns only the caller's own linked
        record; callers must not treat this as a cross-tenant listing API.
        Implementations must fail closed (return None) when the identity cannot
        be uniquely resolved.
        """
        raise NotImplementedError

    @abstractmethod
    async def link_identity(
        self,
        company_id: CompanyId,
        user_id: UserId,
        identity_id: str,
    ) -> User | None:
        """Link an unlinked row to a verified identity; never overwrite a link."""
        raise NotImplementedError

    @abstractmethod
    async def list_users_with_identity_link_gap(
        self,
        company_id: CompanyId | None = None,
    ) -> list[User]:
        """List users whose identity link is missing or email-shaped.

        The optional company scope exists only for the operator backfill. When it
        is None the platform-scoped repair reads across companies.
        """
        raise NotImplementedError

    @abstractmethod
    async def repair_identity_link(
        self,
        company_id: CompanyId,
        user_id: UserId,
        identity_id: str,
    ) -> User | None:
        """Replace a missing or email-shaped link with the real subject.

        A correct subject-shaped link is never overwritten; that returns None.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_user_by_invitation_code(
        self,
        company_id: CompanyId,
        invitation_code: str,
    ) -> User | None:
        """Get a user by invitation code within the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def update_invitation_code(
        self,
        company_id: CompanyId,
        user_id: UserId,
        invitation_code: str | None,
        invitation_expires_at: datetime | None,
    ) -> User | None:
        """Update a user's invitation code and expiry."""
        raise NotImplementedError

    @abstractmethod
    async def clear_invitation_code(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Clear the invitation code after successful sign-up."""
        raise NotImplementedError

    @abstractmethod
    async def update_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
        email: str | None = None,
        role: Role | None = None,
        status: UserStatus | None = None,
    ) -> User | None:
        """Update user fields within the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def update_last_active(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Update the user's last_active timestamp to now."""
        raise NotImplementedError

    @abstractmethod
    async def delete_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        """Soft-delete a user (set status to INACTIVE)."""
        raise NotImplementedError

    @abstractmethod
    async def permanently_delete_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        """Remove a user row outright within the tenant scope.

        Used only to roll back an invitation that never reached the recipient.
        This is not the operator-facing deactivation path; soft delete remains
        the way users are retired. Returns True when a row was removed.
        """
        raise NotImplementedError

    @abstractmethod
    async def reset_mfa(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Reset MFA status for a user."""
        raise NotImplementedError

    @abstractmethod
    async def resend_invite(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        """Resend invitation email for an invited user."""
        raise NotImplementedError

    @abstractmethod
    async def list_users(
        self,
        company_id: CompanyId,
    ) -> list[User]:
        """List all users in the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def count_users_by_role(
        self,
        company_id: CompanyId,
        role: Role,
    ) -> int:
        """Count users by role in the tenant scope."""
        raise NotImplementedError

    @abstractmethod
    async def count_all_users(
        self,
        company_id: CompanyId,
    ) -> int:
        """Count all users in the tenant scope."""
        raise NotImplementedError
