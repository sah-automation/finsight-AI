"""Request contract for issuing a profile-photo upload target."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PhotoUploadRequest(BaseModel):
    """Declared type and size of the photo, plus its optional confirmation key."""

    content_type: str = Field(description='image/png or image/jpeg.')
    size_bytes: int = Field(description='Photo size in bytes, at most 2097152.')
    key: str | None = Field(
        default=None,
        description='Object key to confirm after the direct upload; omit to issue a target.',
    )
