"""API models for notification preferences (Phase 2.6)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class NotificationPreferenceItem(BaseModel):
    """A single notification preference item."""

    event_type: str = Field(..., description='Event type identifier')
    email_enabled: bool = Field(..., description='Whether email notifications are enabled')
    push_enabled: bool = Field(..., description='Whether push notifications are enabled')


class NotificationPreferencesResponse(BaseModel):
    """Response for GET /notifications."""

    contract_version: int = Field(default=1, description='Contract version')
    items: list[NotificationPreferenceItem] = Field(
        ..., description='List of notification preferences'
    )


class NotificationPreferencesRequest(BaseModel):
    """Request for PUT /notifications."""

    event_type: str = Field(..., description='Event type to update')
    email_enabled: bool | None = Field(default=None, description='Email enabled state (optional)')
    push_enabled: bool | None = Field(default=None, description='Push enabled state (optional)')


__all__ = [
    'NotificationPreferenceItem',
    'NotificationPreferencesRequest',
    'NotificationPreferencesResponse',
]
