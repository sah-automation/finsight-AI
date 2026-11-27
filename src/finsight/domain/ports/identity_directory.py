"""Port for the identity operations the profile flows require.

The identity provider knows the login identity (``sub``/username) and the
mutable profile attributes (name, email). This port deliberately exposes only
those operations; password, MFA and user provisioning stay in the provider's
own flows.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.value_objects.email_change_challenge import EmailChangeChallenge
    from finsight.domain.value_objects.identity_attributes import IdentityAttributes


class IdentityDirectory(ABC):
    """Read and update a caller's own identity attributes."""

    @abstractmethod
    async def get_attributes(self, company_id: CompanyId, identity_id: str) -> IdentityAttributes:
        """Read the caller's attributes, including any pending email."""
        raise NotImplementedError

    @abstractmethod
    async def find_identity_id_by_email(self, company_id: CompanyId, email: str) -> str | None:
        """Find an identity id by a current (verified) email address."""
        raise NotImplementedError

    @abstractmethod
    async def set_name(
        self, company_id: CompanyId, identity_id: str, name: str
    ) -> IdentityAttributes:
        """Set the caller's display name and return the updated attributes."""
        raise NotImplementedError

    @abstractmethod
    async def request_email_change(
        self, company_id: CompanyId, identity_id: str, email: str
    ) -> EmailChangeChallenge:
        """Issue a code for a new email; a fresh request supersedes the last."""
        raise NotImplementedError

    @abstractmethod
    async def verify_email_change(
        self, company_id: CompanyId, identity_id: str, code: str
    ) -> IdentityAttributes:
        """Commit a pending email after its code is checked."""
        raise NotImplementedError
