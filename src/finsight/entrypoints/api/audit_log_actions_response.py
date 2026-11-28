"""API model for available audit log actions (Phase 2.6)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AuditLogActionsResponse(BaseModel):
    """Response for GET /audit-logs/actions."""

    contract_version: int = Field(default=1, description='Contract version')
    actions: list[str] = Field(..., description='Distinct action values for the company')


__all__ = ['AuditLogActionsResponse']
