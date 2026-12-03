"""Attributes the organisation's identity directory holds for a person."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IdentityAttributes:
    """The subset of identity-directory attributes the profile flows use.

    ``pending_email`` is non-null only while a verification code is
    outstanding; the person's login email stays ``email`` until the code is
    confirmed.
    """

    identity_id: str
    email: str
    name: str = ''
    pending_email: str | None = None
