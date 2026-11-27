"""Request contract for requesting an email-verification code."""

from __future__ import annotations

from pydantic import BaseModel, Field


class EmailChangeRequest(BaseModel):
    """The new email address, which stays pending until verification."""

    email: str = Field(description='New email address to verify.')
