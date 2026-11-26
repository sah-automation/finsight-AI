"""API models for users management (Phase 2.6)."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 - needed for model_rebuild()
from typing import TYPE_CHECKING

from pydantic import BaseModel, EmailStr, Field

if TYPE_CHECKING:
    pass  # noqa: TC005 - kept for consistency with other response model files


class UserListItem(BaseModel):
    """A single user item in the list response."""

    user_id: str = Field(..., description='Unique user identifier')
    email: str = Field(..., description='User email address')
    role: str = Field(..., description='User role identifier')
    role_name: str = Field(..., description='Human-readable role name')
    mfa_status: str = Field(..., description='MFA status: enabled, required_not_setup, not_set_up')
    status: str = Field(..., description='User status: active, invited, inactive')
    last_active: datetime | None = Field(default=None, description='Last active timestamp')
    is_current_user: bool = Field(..., description='Whether this is the current authenticated user')


class UserListResponse(BaseModel):
    """Response for GET /users."""

    contract_version: int = Field(default=1, description='Contract version')
    items: list[UserListItem] = Field(..., description='List of users')
    seat_limit: int = Field(..., description='Maximum number of users allowed')
    seat_usage: int = Field(..., description='Current number of users')
    role_limits: dict[str, int] = Field(..., description='Per-role maximum limits')


class InviteUserRequest(BaseModel):
    """Request for POST /users."""

    email: EmailStr = Field(..., description='Email address of the user to invite')
    role: str = Field(..., description='Role identifier for the new user')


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


class UpdateUserRequest(BaseModel):
    """Request for PATCH /users/{user_id}."""

    role: str | None = Field(default=None, description='New role identifier (optional)')
    email: EmailStr | None = Field(default=None, description='New email address (optional)')


class MfaResetResponse(BaseModel):
    """Response for POST /users/{user_id}/reset-mfa."""

    message: str = Field(..., description='Human-readable message')
    requires_setup_at_next_signin: bool = Field(
        ..., description='Whether user must set up MFA at next sign-in'
    )


__all__ = [
    'InviteUserRequest',
    'MfaResetResponse',
    'UpdateUserRequest',
    'UserListItem',
    'UserListResponse',
    'UserResponse',
]


# Rebuild models to resolve forward references for OpenAPI schema generation
UserListItem.model_rebuild()
UserListResponse.model_rebuild()
UserResponse.model_rebuild()
InviteUserRequest.model_rebuild()
UpdateUserRequest.model_rebuild()
MfaResetResponse.model_rebuild()
