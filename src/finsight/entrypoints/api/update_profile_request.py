"""Request contract for updating the caller's own profile."""

from __future__ import annotations

from pydantic import BaseModel, Field


class UpdateProfileRequest(BaseModel):
    """Optional profile edits; validation copy is returned by the endpoint."""

    name: str | None = Field(
        default=None,
        description='Display name, trimmed to 1..100 characters.',
    )
    company_name: str | None = Field(
        default=None,
        description='Company display name, trimmed to 1..100 characters.',
    )
