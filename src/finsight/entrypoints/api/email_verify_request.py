"""Request contract for confirming an email-verification code."""

from __future__ import annotations

from pydantic import BaseModel, Field


class EmailVerifyRequest(BaseModel):
    """The six-digit code issued by the email-change request."""

    code: str = Field(description='Exactly six digits.')
