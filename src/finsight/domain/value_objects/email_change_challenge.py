"""A newly issued email-verification challenge."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EmailChangeChallenge:
    """The six-digit code issued for a pending email change.

    The code is returned to the application layer so the API can hand it to
    the delivery mechanism; it is never placed in a URL, a log or a response.
    """

    code: str
    expires_in_seconds: int = 600
