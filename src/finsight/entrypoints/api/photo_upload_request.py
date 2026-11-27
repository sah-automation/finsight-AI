"""Request contract for issuing a profile-photo upload target."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PhotoUploadRequest(BaseModel):
    """Declared type and size of the photo the client will upload."""

    content_type: str = Field(description='image/png or image/jpeg.')
    size_bytes: int = Field(description='Photo size in bytes, at most 2097152.')
