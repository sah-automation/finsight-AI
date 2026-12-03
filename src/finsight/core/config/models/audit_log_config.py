"""Audit Log Configuration models."""

from __future__ import annotations

from pydantic import Field

from .strict_base_model import StrictBaseModel


class AuditLogConfig(StrictBaseModel):
    """Configuration for audit log pagination."""

    page_size_default: int = Field(default=50, ge=1, le=100)
    page_size_max: int = Field(default=100, ge=1, le=100)

    @property
    def page_size_bounds(self) -> tuple[int, int]:
        """Return (min, max) page size bounds."""
        return (1, self.page_size_max)
