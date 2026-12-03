"""Port for delivering identity email: verification codes and invitations."""

from __future__ import annotations

from abc import ABC, abstractmethod


class VerificationCodeSender(ABC):
    """Deliver identity email without logging addresses or provider details."""

    @abstractmethod
    async def send(self, *, email: str, code: str, expires_in_seconds: int) -> None:
        """Send the code without logging it or echoing provider details."""
        raise NotImplementedError

    @abstractmethod
    async def send_invitation(self, *, email: str) -> None:
        """Deliver a fresh invitation to a user in invited status."""
        raise NotImplementedError
