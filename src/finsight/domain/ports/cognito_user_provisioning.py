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
    ) -> None:
        """Create a user in Cognito.

        Args:
            email: User's email address (used as username).
            company_id: Company ID to store as custom attribute.
            temporary_password: Optional temporary password. If not provided,
                a secure random one will be generated.

        Raises:
            Exception: If user creation fails (caller should handle).
        """
        raise NotImplementedError
