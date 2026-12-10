"""Tests for the identity-link backfill use case."""

from __future__ import annotations

from typing import Any

import pytest

from finsight.adapters.repositories.user_repository import UserRepository
from finsight.application.onboarding.backfill_identity_links import BackfillIdentityLinks
from finsight.core.types import CompanyId, Role, UserId

pytestmark = pytest.mark.unit

COMPANY = CompanyId('company-a')
OTHER_COMPANY = CompanyId('company-b')
USER = UserId('user-1')
OTHER_USER = UserId('user-2')


class _FakeSubjectLookup:
    def __init__(self, subjects: dict[str, str | None], failures: set[str] | None = None) -> None:
        self._subjects = subjects
        self._failures = failures or set()
        self.lookups: list[str] = []

    async def lookup_subject(self, email: str) -> str | None:
        self.lookups.append(email)
        if email in self._failures:
            raise RuntimeError('Cognito is unreachable')
        return self._subjects.get(email)

    async def create_user(self, *args: Any, **kwargs: Any) -> str | None:
        raise NotImplementedError


def _repository() -> UserRepository:
    return UserRepository()


async def _seed(repository: UserRepository) -> None:
    await repository.create_user(COMPANY, USER, 'alice@example.com', Role('company_admin'))
    await repository.create_user(
        OTHER_COMPANY, OTHER_USER, 'bob@example.com', Role('company_admin')
    )
    await repository.link_identity(OTHER_COMPANY, OTHER_USER, 'bob@example.com')


def _use_case(
    repository: UserRepository,
    subjects: dict[str, str | None],
    failures: set[str] | None = None,
) -> BackfillIdentityLinks:
    return BackfillIdentityLinks(
        user_repository=repository,
        cognito_user_provisioning=_FakeSubjectLookup(subjects, failures),  # type: ignore[arg-type]
    )


class TestBackfillIdentityLinks:
    async def test_dry_run_reports_planned_changes_without_writing(self) -> None:
        repository = _repository()
        await _seed(repository)

        entries = await _use_case(
            repository,
            {'alice@example.com': 'sub-alice', 'bob@example.com': 'sub-bob'},
        ).run(dry_run=True)

        assert [(str(entry.user_id), entry.outcome) for entry in entries] == [
            (str(USER), 'planned'),
            (str(OTHER_USER), 'planned'),
        ]
        assert await repository.resolve_identity('sub-alice') is None
        assert (await repository.get_user_by_identity_id(OTHER_COMPANY, 'bob@example.com')).id == (
            OTHER_USER
        )

    async def test_apply_writes_only_the_mismatched_records(self) -> None:
        repository = _repository()
        await _seed(repository)
        third = UserId('user-3')
        await repository.create_user(COMPANY, third, 'carol@example.com', Role('company_admin'))
        await repository.link_identity(COMPANY, third, 'sub-carol')

        entries = await _use_case(
            repository,
            {
                'alice@example.com': 'sub-alice',
                'bob@example.com': 'sub-bob',
                'carol@example.com': 'sub-carol',
            },
        ).run(dry_run=False)

        assert {entry.outcome for entry in entries} == {'applied'}
        assert {str(entry.user_id) for entry in entries} == {str(USER), str(OTHER_USER)}
        assert (await repository.resolve_identity('sub-alice')).id == USER
        assert (await repository.resolve_identity('sub-bob')).id == OTHER_USER

    async def test_a_second_apply_is_a_no_op(self) -> None:
        repository = _repository()
        await _seed(repository)
        use_case = _use_case(
            repository,
            {'alice@example.com': 'sub-alice', 'bob@example.com': 'sub-bob'},
        )

        await use_case.run(dry_run=False)
        second = await use_case.run(dry_run=False)

        assert second == ()

    async def test_a_lookup_failure_is_reported_for_the_affected_user(self) -> None:
        repository = _repository()
        await _seed(repository)

        entries = await _use_case(
            repository,
            {'bob@example.com': 'sub-bob'},
            failures={'alice@example.com'},
        ).run(dry_run=False)

        by_user = {str(entry.user_id): entry for entry in entries}
        assert by_user[str(USER)].outcome == 'failed'
        assert 'Cognito is unreachable' in (by_user[str(USER)].error or '')
        assert by_user[str(OTHER_USER)].outcome == 'applied'
        assert await repository.resolve_identity('sub-alice') is None

    async def test_a_missing_subject_is_reported_for_the_affected_user(self) -> None:
        repository = _repository()
        await _seed(repository)

        entries = await _use_case(repository, {}).run(dry_run=False)

        assert {entry.outcome for entry in entries} == {'failed'}
        assert all(entry.error for entry in entries)

    async def test_company_scope_limits_the_candidates(self) -> None:
        repository = _repository()
        await _seed(repository)

        entries = await _use_case(
            repository,
            {'alice@example.com': 'sub-alice', 'bob@example.com': 'sub-bob'},
        ).run(company_id=COMPANY, dry_run=True)

        assert [str(entry.user_id) for entry in entries] == [str(USER)]
