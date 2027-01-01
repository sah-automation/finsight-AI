"""Config-driven context window sizes for ordered-block source viewing."""

from __future__ import annotations

from pydantic import Field, model_validator

from .strict_base_model import StrictBaseModel


class SourceViewerContextWindowConfig(StrictBaseModel):
    """Bounds and default block counts for a cited chunk's context window."""

    min_blocks: int = Field(default=5, ge=1, le=2000)
    max_blocks: int = Field(default=200, ge=1, le=2000)
    fallback_blocks: int = Field(default=20, ge=1, le=2000)
    pdf_same_page_blocks: int = Field(default=30, ge=1, le=2000)
    word_section_blocks: int = Field(default=40, ge=1, le=2000)
    table_row_window: int = Field(default=10, ge=1, le=2000)

    @model_validator(mode='after')
    def _validate_bounds(self) -> SourceViewerContextWindowConfig:
        if self.max_blocks < self.min_blocks:
            raise ValueError('source_viewer_context_window.max_blocks must be >= min_blocks')
        for name in (
            'fallback_blocks',
            'pdf_same_page_blocks',
            'word_section_blocks',
        ):
            value = getattr(self, name)
            if not self.min_blocks <= value <= self.max_blocks:
                raise ValueError(
                    f'source_viewer_context_window.{name} must be between min_blocks and max_blocks'
                )
        return self
