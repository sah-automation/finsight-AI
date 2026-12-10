"""Operator use case: repair user identity links from Cognito subjects."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .models import IdentityLinkRepairEntry

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.entities.user import User
    from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning
    from finsight.domain.ports.user_repository import UserRepository

_PLANNED = 'planned'
_APPLIED = 'applied'
_UNCHANGED = 'unchanged'
_FAILED = 'failed'


class BackfillIdentityLinks:
    """Rebuild missing or email-shaped identity links from authoritative subjects.

    Dry-run by default at the command layer. The use case itself is read-only
    when ``dry_run`` is true and writes only rows whose link still needs repair.
    """

    def __init__(
        self,
        *,
        user_repository: UserRepository,
        cognito_user_provisioning: CognitoUserProvisioning,
    ) -> None:
        self._user_repository = user_repository
        self._provisioning = cognito_user_provisioning

    async def run(
        self,
        *,
        company_id: CompanyId | None = None,
        dry_run: bool = True,
    ) -> tuple[IdentityLinkRepairEntry, ...]:
        """Return one entry per repairable user, applying writes unless dry-run."""
        users = await self._user_repository.list_users_with_identity_link_gap(company_id)
        return tuple([await self._repair_one(user, dry_run) for user in users])

    async def _repair_one(self, user: User, dry_run: bool) -> IdentityLinkRepairEntry:
        subject, error = await self._lookup_subject(user.email)
        if error is not None or subject is None:
            return _entry(user, subject=None, outcome=_FAILED, error=error or 'No subject found.')
        if user.identity_id == subject:
            return _entry(user, subject=subject, outcome=_UNCHANGED)
        if dry_run:
            return _entry(user, subject=subject, outcome=_PLANNED)
        return await self._write_link(user, subject)

    async def _lookup_subject(self, email: str) -> tuple[str | None, str | None]:
        try:
            return await self._provisioning.lookup_subject(email), None
        except Exception as exc:  # noqa: BLE001 - every lookup failure is reported per user
            return None, f'Cognito lookup failed: {exc}'

    async def _write_link(self, user: User, subject: str) -> IdentityLinkRepairEntry:
        try:
            updated = await self._user_repository.repair_identity_link(
                user.company_id, user.id, subject
            )
        except Exception as exc:  # noqa: BLE001 - every write failure is reported per user
            return _entry(
                user, subject=subject, outcome=_FAILED, error=f'Database write failed: {exc}'
            )
        if updated is None:
            return _entry(
                user,
                subject=subject,
                outcome=_FAILED,
                error='The identity link was not updated.',
            )
        return _entry(updated, subject=subject, outcome=_APPLIED)


def _entry(
    user: User,
    *,
    subject: str | None,
    outcome: str,
    error: str | None = None,
) -> IdentityLinkRepairEntry:
    return IdentityLinkRepairEntry(
        company_id=user.company_id,
        user_id=user.id,
        current_identity_id=user.identity_id,
        subject=subject,
        outcome=outcome,
        error=error,
    )
