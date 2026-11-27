"""Response contract for a profile-photo upload target."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PhotoUploadResponse(BaseModel):
    """A short-lived direct-upload target and the constraints it enforces."""

    upload_url: str = Field(description='Short-lived presigned PUT target.')
    key: str = Field(description='Object key recorded against the caller.')
    max_bytes: int = Field(default=2097152, description='Maximum accepted photo size.')
    content_types: list[str] = Field(
        default_factory=lambda: ['image/png', 'image/jpeg'],
        description='Accepted content types.',
    )
