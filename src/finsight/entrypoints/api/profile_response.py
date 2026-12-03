"""Response contract for the caller's own profile."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProfileResponse(BaseModel):
    """The authenticated caller's profile, scoped by the BFF session."""

    contract_version: int = Field(default=1, description='Profile contract version.')
    name: str = Field(description='Display name, empty when the directory holds none.')
    email: str = Field(description='Current sign-in email address.')
    company_name: str = Field(description='Company display name.')
    role: str = Field(description='Role identifier assigned by an administrator.')
    role_name: str | None = Field(default=None, description='Human-readable role name.')
    photo_url: str | None = Field(default=None, description='Short-lived photo URL.')
    email_pending: bool = Field(description='Whether a verification code is outstanding.')
