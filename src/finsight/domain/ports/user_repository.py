"""Port for user data access."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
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
        """Create a user record. Returns the created user."""
        raise NotImplementedError

    @abstractmethod
    async def get_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Get a user by id within the tenant scope."""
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
    async def list_users(
        self,
        company_id: CompanyId,
    ) -> list[User]:
        """List users within the tenant scope."""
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
        """Update a user's email, role or status; return the updated row or None."""
        raise NotImplementedError

    @abstractmethod
    async def delete_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        """Deactivate a user while preserving the row. Returns True on transition."""
        raise NotImplementedError

    @abstractmethod
    async def reset_mfa(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Reset MFA for a user, requiring setup at next sign-in.
        Returns the updated user or None if not found.
        """
        raise NotImplementedError

    @abstractmethod
    async def resend_invite(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        """Resend invitation email for a user.
        Returns True if invitation was resent (user exists and was in invited status).
        """
        raise NotImplementedError

    @abstractmethod
    async def get_user_by_identity_id(
        self,
        company_id: CompanyId,
        identity_id: str,
    ) -> User | None:
        """Resolve the caller's row from the identity provider's subject id."""
        raise NotImplementedError

    @abstractmethod
    async def link_identity(
        self,
        company_id: CompanyId,
        user_id: UserId,
        identity_id: str,
    ) -> User | None:
        """Backfill the identity id for a row matched by sign-in email."""
        raise NotImplementedError

    @abstractmethod
    async def update_name(
        self,
        company_id: CompanyId,
        user_id: UserId,
        name: str,
    ) -> User | None:
        """Update the user's display name."""
        raise NotImplementedError

    @abstractmethod
    async def set_email(
        self,
        company_id: CompanyId,
        user_id: UserId,
        email: str,
    ) -> User | None:
        """Commit a verified email address."""
        raise NotImplementedError

    @abstractmethod
    async def set_photo_key(
        self,
        company_id: CompanyId,
        user_id: UserId,
        photo_key: str | None,
    ) -> User | None:
        """Record or clear the user's avatar object key."""
        raise NotImplementedError

    @abstractmethod
    async def count_users_by_role(
        self,
        company_id: CompanyId,
        role: Role,
    ) -> int:
        """Count users with a specific role within the company."""
        raise NotImplementedError

    @abstractmethod
    async def count_all_users(
        self,
        company_id: CompanyId,
    ) -> int:
        """Count all users within the company."""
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
        invitation_expires_at: str | None,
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
