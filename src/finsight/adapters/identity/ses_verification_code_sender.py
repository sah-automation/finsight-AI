"""SES adapter for delivering identity verification codes and invitations."""

from __future__ import annotations

from typing import Any

from finsight.core.errors import EmailDeliveryError
from finsight.domain.ports.verification_code_sender import VerificationCodeSender

_SUBJECT = 'Your FinSight verification code'
_INVITATION_SUBJECT = 'Your FinSight invitation'
_INVITATION_BODY = 'You have been invited to FinSight. Sign in to accept your invitation.'


class SesVerificationCodeSender(VerificationCodeSender):
    """Send one-time codes and invitations through the injected SES client."""

    def __init__(self, *, client: Any, source_email: str) -> None:
        self._client = client
        self._source_email = source_email

    async def send(self, *, email: str, code: str, expires_in_seconds: int) -> None:
        """Send the code as plain text without logging it."""
        body = (
            f'Your FinSight verification code is {code}. '
            f'It expires in {expires_in_seconds} seconds.'
        )
        try:
            self._client.send_email(
                Source=self._source_email,
                Destination={'ToAddresses': [email]},
                Message={
                    'Subject': {'Data': _SUBJECT, 'Charset': 'UTF-8'},
                    'Body': {'Text': {'Data': body, 'Charset': 'UTF-8'}},
                },
            )
        except Exception as exc:
            raise EmailDeliveryError('Unable to deliver the verification code.') from exc

    async def send_invitation(self, *, email: str) -> None:
        """Send a fresh invitation as plain text without logging it."""
        try:
            self._client.send_email(
                Source=self._source_email,
                Destination={'ToAddresses': [email]},
                Message={
                    'Subject': {'Data': _INVITATION_SUBJECT, 'Charset': 'UTF-8'},
                    'Body': {'Text': {'Data': _INVITATION_BODY, 'Charset': 'UTF-8'}},
                },
            )
        except Exception as exc:
            raise EmailDeliveryError('Unable to deliver the invitation.') from exc
