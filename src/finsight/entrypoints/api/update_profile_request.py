"""Request contract for updating the caller's own display name."""

from __future__ import annotations

from pydantic import BaseModel, Field


class UpdateProfileRequest(BaseModel):
    """A new display name; validation copy is returned by the endpoint."""

    name: str = Field(description='Display name, trimmed to 1..100 characters.')
