"""API models for user requests (Phase 2.6)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class InviteUserRequest(BaseModel):
    """Request for POST /users."""

    email: EmailStr = Field(..., description='Email address of the user to invite')
    role: str = Field(..., description='Role identifier for the new user')


class UpdateUserRequest(BaseModel):
    """Request for PATCH /users/{user_id}."""

    role: str | None = Field(default=None, description='New role identifier (optional)')
    email: EmailStr | None = Field(default=None, description='New email address (optional)')
    status: Literal['active', 'inactive'] | None = Field(
        default=None, description='New account status; active reactivates a deactivated user'
    )


__all__ = [
    'InviteUserRequest',
    'UpdateUserRequest',
]


# Rebuild models to resolve forward references for OpenAPI schema generation
InviteUserRequest.model_rebuild()
UpdateUserRequest.model_rebuild()
