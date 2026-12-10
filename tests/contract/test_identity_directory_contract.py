"""Contract tests for the IdentityDirectory port.

Issue #409 introduces one port for the identity operations the profile flows
need: read attributes, set the display name, request and verify an email
change, and resolve an identity id by email. Both adapters must satisfy the
same obligations; the Cognito adapter is exercised through a stubbed provider
client because CI has no user pool.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pytest

from finsight.adapters.identity.cognito_identity_directory import CognitoIdentityDirectory
from finsight.adapters.identity.development_identity_directory import (
    DevelopmentIdentityDirectory,
)
from finsight.core.errors import ValidationError
from finsight.domain.value_objects.identity_attributes import IdentityAttributes

if TYPE_CHECKING:
    from finsight.domain.ports.identity_directory import IdentityDirectory

pytestmark = pytest.mark.contract

COMPANY = 'company-a'
IDENTITY = 'sub-1'
ALICE = 'alice@example.com'
NEW_EMAIL = 'new@example.com'


class _StubCognitoClient:
    """Minimal admin API stub mirroring the calls the adapter is allowed to make."""

    def __init__(self) -> None:
        self.users: dict[str, dict[str, str]] = {
            IDENTITY: {'sub': IDENTITY, 'email': ALICE, 'name': 'Alice'},
        }
        self.updated: list[dict[str, str]] = []

    @staticmethod
    def _as_attributes(values: dict[str, str]) -> list[dict[str, str]]:
        return [{'Name': name, 'Value': value} for name, value in values.items()]

    def admin_get_user(self, **kwargs: Any) -> dict[str, Any]:
        # AdminGetUser returns `UserAttributes` (unlike ListUsers, whose
        # `Users[]` entries carry `Attributes`). Mirror the real API here so the
        # contract catches a wrong response key.
        return {'UserAttributes': self._as_attributes(self.users[kwargs['Username']])}

    def admin_update_user_attributes(self, **kwargs: Any) -> None:
        values = self.users.setdefault(kwargs['Username'], {})
        for attribute in kwargs.get('UserAttributes', []):
            values[attribute['Name']] = attribute['Value']
        self.updated.append(dict(kwargs.get('UserAttributes', [])))

    def list_users(self, **kwargs: Any) -> dict[str, Any]:
        wanted = kwargs.get('Filter', '').split('=', 1)[-1].strip('"')
        return {
            'Users': [
                {'Attributes': self._as_attributes(values)}
                for values in self.users.values()
                if values.get('email') == wanted
            ]
        }


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += seconds


@dataclass
class _RecordingCodeSender:
    sent: list[tuple[str, str, int]] = field(default_factory=list)

    async def send(self, *, email: str, code: str, expires_in_seconds: int) -> None:
        self.sent.append((email, code, expires_in_seconds))


class _FailingCodeSender:
    async def send(self, *, email: str, code: str, expires_in_seconds: int) -> None:
        raise RuntimeError('delivery unavailable')


@dataclass
class _Harness:
    directory: IdentityDirectory
    sender: _RecordingCodeSender
    clock: _Clock


def _make_development(sender: _RecordingCodeSender, clock: _Clock) -> IdentityDirectory:
    return DevelopmentIdentityDirectory(
        users={
            IDENTITY: IdentityAttributes(identity_id=IDENTITY, email=ALICE, name='Alice'),
        },
        code_sender=sender,
        clock=clock,
    )


def _make_cognito(sender: _RecordingCodeSender, clock: _Clock) -> IdentityDirectory:
    return CognitoIdentityDirectory(
        client=_StubCognitoClient(),
        user_pool_id='pool-1',
        code_sender=sender,
        clock=clock,
    )


@pytest.fixture(params=[_make_development, _make_cognito], ids=['development', 'cognito'])
def harness(request: pytest.FixtureRequest) -> _Harness:
    factory = request.param
    assert callable(factory)
    sender = _RecordingCodeSender()
    clock = _Clock()
    return _Harness(directory=factory(sender, clock), sender=sender, clock=clock)


@pytest.fixture
def directory(harness: _Harness) -> IdentityDirectory:
    return harness.directory


class TestIdentityDirectoryContract:
    async def test_get_attributes_returns_identity_email_and_name(
        self, directory: IdentityDirectory
    ) -> None:
        attributes = await directory.get_attributes(COMPANY, IDENTITY)

        assert attributes.identity_id == IDENTITY
        assert attributes.email == ALICE
        assert attributes.name == 'Alice'
        assert attributes.pending_email is None

    async def test_set_name_trims_persists_and_re_reads(self, directory: IdentityDirectory) -> None:
        updated = await directory.set_name(COMPANY, IDENTITY, '  Alice Example  ')

        assert updated.name == 'Alice Example'
        assert (await directory.get_attributes(COMPANY, IDENTITY)).name == 'Alice Example'

    async def test_email_change_is_pending_until_verified(
        self, directory: IdentityDirectory
    ) -> None:
        challenge = await directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)

        assert len(challenge.code) == 6
        assert challenge.code.isdigit()

        pending = await directory.get_attributes(COMPANY, IDENTITY)
        assert pending.email == ALICE
        assert pending.pending_email == NEW_EMAIL

        committed = await directory.verify_email_change(COMPANY, IDENTITY, challenge.code)
        assert committed.email == NEW_EMAIL
        assert committed.pending_email is None
        assert (await directory.get_attributes(COMPANY, IDENTITY)).email == NEW_EMAIL

    async def test_wrong_code_does_not_change_anything(self, directory: IdentityDirectory) -> None:
        await directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)

        with pytest.raises(ValidationError, match=r'Enter the 6-digit code\.'):
            await directory.verify_email_change(COMPANY, IDENTITY, '000000')

        unchanged = await directory.get_attributes(COMPANY, IDENTITY)
        assert unchanged.email == ALICE
        assert unchanged.pending_email == NEW_EMAIL

    async def test_incomplete_code_is_rejected(self, directory: IdentityDirectory) -> None:
        await directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)

        with pytest.raises(ValidationError, match=r'Enter the 6-digit code\.'):
            await directory.verify_email_change(COMPANY, IDENTITY, '123')

    async def test_second_request_supersedes_the_first(self, directory: IdentityDirectory) -> None:
        first = await directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)
        second = await directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)

        with pytest.raises(ValidationError, match=r'Enter the 6-digit code\.'):
            await directory.verify_email_change(COMPANY, IDENTITY, first.code)

        committed = await directory.verify_email_change(COMPANY, IDENTITY, second.code)
        assert committed.email == NEW_EMAIL

    async def test_request_delivers_the_code_to_the_new_address(self, harness: _Harness) -> None:
        challenge = await harness.directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)

        assert harness.sender.sent == [(NEW_EMAIL, challenge.code, challenge.expires_in_seconds)]

    async def test_expired_code_is_rejected(self, harness: _Harness) -> None:
        challenge = await harness.directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)
        harness.clock.advance(challenge.expires_in_seconds + 1)

        with pytest.raises(ValidationError, match=r'Enter the 6-digit code\.'):
            await harness.directory.verify_email_change(COMPANY, IDENTITY, challenge.code)

        unchanged = await harness.directory.get_attributes(COMPANY, IDENTITY)
        assert unchanged.email == ALICE
        assert unchanged.pending_email == NEW_EMAIL

    @pytest.mark.parametrize(
        'factory', [_make_development, _make_cognito], ids=['development', 'cognito']
    )
    async def test_failed_delivery_leaves_no_pending(self, factory: Any) -> None:
        directory = factory(_FailingCodeSender(), _Clock())

        with pytest.raises(RuntimeError, match='delivery unavailable'):
            await directory.request_email_change(COMPANY, IDENTITY, NEW_EMAIL)

        unchanged = await directory.get_attributes(COMPANY, IDENTITY)
        assert unchanged.email == ALICE
        assert unchanged.pending_email is None
