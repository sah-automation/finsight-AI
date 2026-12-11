"""API models for user list response (Phase 2.6)."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 - needed for model_rebuild()

from pydantic import BaseModel, Field


class UserListItem(BaseModel):
    """A single user item in the list response."""

    user_id: str = Field(..., description='Unique user identifier')
    email: str = Field(..., description='User email address')
    name: str | None = Field(default=None, description='User full name')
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
    role_change_propagation_seconds: int = Field(
        default=60,
        description='Seconds before a role change takes effect across the fleet',
    )


__all__ = [
    'UserListItem',
    'UserListResponse',
]


# Rebuild models to resolve forward references for OpenAPI schema generation
UserListItem.model_rebuild()
UserListResponse.model_rebuild()
