"""API model for user response (Phase 2.6)."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 - needed for model_rebuild()

from pydantic import BaseModel, Field


class UserResponse(BaseModel):
    """Response for POST/PATCH /users."""

    contract_version: int = Field(default=1, description='Contract version')
    user_id: str = Field(..., description='Unique user identifier')
    email: str = Field(..., description='User email address')
    role: str = Field(..., description='User role identifier')
    role_name: str = Field(..., description='Human-readable role name')
    mfa_status: str = Field(..., description='MFA status')
    status: str = Field(..., description='User status')
    last_active: datetime | None = Field(default=None, description='Last active timestamp')
    created_at: datetime | None = Field(default=None, description='Creation timestamp')


__all__ = [
    'UserResponse',
]


# Rebuild model to resolve forward references for OpenAPI schema generation
UserResponse.model_rebuild()
