"""API model for MFA reset response (Phase 2.6)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class MfaResetResponse(BaseModel):
    """Response for POST /users/{user_id}/reset-mfa."""

    message: str = Field(..., description='Human-readable message')
    requires_setup_at_next_signin: bool = Field(
        ..., description='Whether user must set up MFA at next sign-in'
    )


__all__ = [
    'MfaResetResponse',
]


# Rebuild model to resolve forward references for OpenAPI schema generation
MfaResetResponse.model_rebuild()
