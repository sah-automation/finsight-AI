"""Development-only in-memory adapter for the CognitoUserProvisioning port."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Any

from finsight.core.errors import InvitationRecipientNotFoundError
from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning

if TYPE_CHECKING:
    from finsight.core.types import CompanyId


class DevelopmentUserProvisioningRecorder(CognitoUserProvisioning):
    """Record provider provisioning instead of contacting a real user pool.

    Local development has no Cognito admin API. This adapter keeps the same
    contract so invitation flows can be exercised end to end: the first
    invitation creates an in-memory subject, and a resend reuses it. A resend
    for an address this process never invited reports the same "recipient not
    found" outcome the provider would, which lets the caller repair the row.
    """

    def __init__(self) -> None:
        self._subjects: dict[str, str] = {}
        self.created: list[dict[str, Any]] = []
        self.resent: list[str] = []

    async def create_user(
        self,
        email: str,
        company_id: CompanyId,
        temporary_password: str | None = None,
        role: str | None = None,
    ) -> str | None:
        self.created.append(
            {
                'email': email,
                'company_id': str(company_id),
                'role': role,
            }
        )
        subject = self._subjects.get(email)
        if subject is None:
            subject = f'dev-{secrets.token_hex(16)}'
            self._subjects[email] = subject
        return subject

    async def lookup_subject(self, email: str) -> str | None:
        return self._subjects.get(email)

    async def resend_invitation(self, email: str) -> str | None:
        self.resent.append(email)
        subject = self._subjects.get(email)
        if subject is None:
            raise InvitationRecipientNotFoundError(
                'No development provider account exists for the invitation recipient.'
            )
        return subject

    async def delete_user(self, email: str, company_id: CompanyId) -> bool:
        # Tenant context is carried for the data-access contract; the recorder
        # keys accounts by email exactly like the provider.
        del company_id
        return self._subjects.pop(email, None) is not None


__all__ = ['DevelopmentUserProvisioningRecorder']
