"""Contract tests for the VerificationCodeSender port.

Both adapters must hand the code and its lifetime to the configured delivery
mechanism. The Cognito path uses a stubbed SES client so CI never sends mail.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pytest

from finsight.adapters.identity.development_verification_code_sender import (
    DevelopmentVerificationCodeSender,
)
from finsight.adapters.identity.ses_verification_code_sender import SesVerificationCodeSender

if TYPE_CHECKING:
    from finsight.domain.ports.verification_code_sender import VerificationCodeSender

pytestmark = pytest.mark.contract

EMAIL = 'new@example.com'
CODE = '123456'
TTL = 600


class _StubSesClient:
    """Records the message SES would send without touching the network."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str, int]] = []
        self.invitations: list[str] = []

    def send_email(self, **kwargs: Any) -> None:
        recipient = kwargs['Destination']['ToAddresses'][0]
        body = kwargs['Message']['Body']['Text']['Data']
        code = re.search(r'\b(\d{6})\b', body)
        ttl = re.search(r'\b(\d+) seconds\b', body)
        if code is not None and ttl is not None:
            self.messages.append((recipient, code.group(1), int(ttl.group(1))))
        else:
            self.invitations.append(recipient)


@dataclass
class _Harness:
    sender: VerificationCodeSender
    messages: list[tuple[str, str, int]] = field(default_factory=list)
    invitations: list[str] = field(default_factory=list)


def _make_ses() -> _Harness:
    client = _StubSesClient()
    return _Harness(
        sender=SesVerificationCodeSender(client=client, source_email='noreply@example.com'),
        messages=client.messages,
        invitations=client.invitations,
    )


def _make_development() -> _Harness:
    sender = DevelopmentVerificationCodeSender()
    return _Harness(sender=sender, messages=sender.sent, invitations=sender.invitations)


@pytest.fixture(params=[_make_ses, _make_development], ids=['ses', 'development'])
def harness(request: pytest.FixtureRequest) -> _Harness:
    factory = request.param
    assert callable(factory)
    return factory()


class TestVerificationCodeSenderContract:
    async def test_send_delivers_the_code_and_its_lifetime(self, harness: _Harness) -> None:
        await harness.sender.send(email=EMAIL, code=CODE, expires_in_seconds=TTL)

        assert harness.messages == [(EMAIL, CODE, TTL)]

    async def test_send_invitation_delivers_a_fresh_message(self, harness: _Harness) -> None:
        await harness.sender.send_invitation(email='invitee@example.com')

        assert harness.invitations == ['invitee@example.com']
