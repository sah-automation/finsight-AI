"""Development-only sender that records verification codes in memory."""

from __future__ import annotations

from finsight.domain.ports.verification_code_sender import VerificationCodeSender


class DevelopmentVerificationCodeSender(VerificationCodeSender):
    """Fake delivery for local use; composition never selects it in production."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, int]] = []
        self.invitations: list[str] = []

    async def send(self, *, email: str, code: str, expires_in_seconds: int) -> None:
        """Record the message instead of sending it."""
        self.sent.append((email, code, expires_in_seconds))

    async def send_invitation(self, *, email: str) -> None:
        """Record the invitation instead of sending it."""
        self.invitations.append(email)
