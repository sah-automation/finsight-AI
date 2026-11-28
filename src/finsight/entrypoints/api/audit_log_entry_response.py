"""Audit Log Entry API response model (Phase 2.6)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AuditLogEntryResponse(BaseModel):
    """One audit log entry in the response."""

    model_config = ConfigDict(extra='forbid')

    id: str = Field(..., json_schema_extra={'format': 'uuid'})
    actor_id: str | None = Field(default=None, json_schema_extra={'format': 'uuid'})
    action: str = Field(...)
    resource_type: str = Field(...)
    resource_id: str | None = Field(default=None)
    detail: dict[str, Any] = Field(...)
    actor_display_name: str = Field(...)
    resource_display_text: str = Field(...)
    detail_display_text: str = Field(...)
    created_at: str = Field(..., json_schema_extra={'format': 'date-time'})


__all__ = ['AuditLogEntryResponse']
