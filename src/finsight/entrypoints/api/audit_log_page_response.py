"""Audit Log Page API response model (Phase 2.6)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .audit_log_entry_response import AuditLogEntryResponse  # noqa: TC001


class AuditLogPageResponse(BaseModel):
    """Response for GET /audit-logs."""

    model_config = ConfigDict(extra='forbid')

    contract_version: Literal[1] = Field(..., json_schema_extra={'enum': [1]})
    items: list[AuditLogEntryResponse] = Field(...)
    next_cursor: str | None = Field(..., json_schema_extra={'nullable': True})


AuditLogPageResponse.model_rebuild()


__all__ = ['AuditLogPageResponse']
