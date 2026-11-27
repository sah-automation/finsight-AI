"""Port for delivering a short-lived identity verification code."""

from __future__ import annotations

from abc import ABC, abstractmethod


class VerificationCodeSender(ABC):
    """Deliver a one-time code to the address the caller wants to verify."""

    @abstractmethod
    async def send(self, *, email: str, code: str, expires_in_seconds: int) -> None:
        """Send the code without logging it or echoing provider details."""
        raise NotImplementedError
