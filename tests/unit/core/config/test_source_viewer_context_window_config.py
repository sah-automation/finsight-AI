"""Context window sizes come from config with strict min/max validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from finsight.core.config.loader import ConfigLoader
from finsight.core.config.models.source_viewer_context_window_config import (
    SourceViewerContextWindowConfig,
)


class TestSourceViewerContextWindowConfig:
    def test_config_loads_context_window_section(self) -> None:
        config = ConfigLoader().load('test')
        section = config.source_viewer_context_window
        assert section.min_blocks <= section.fallback_blocks <= section.max_blocks
        assert section.min_blocks <= section.pdf_same_page_blocks <= section.max_blocks
        assert section.min_blocks <= section.word_section_blocks <= section.max_blocks
        assert section.table_row_window >= 1

    def test_max_below_min_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match='max_blocks must be >= min_blocks'):
            SourceViewerContextWindowConfig(min_blocks=20, max_blocks=10)

    @pytest.mark.parametrize(
        'field', ['fallback_blocks', 'pdf_same_page_blocks', 'word_section_blocks']
    )
    def test_sizes_outside_bounds_are_rejected(self, field: str) -> None:
        with pytest.raises(ValidationError, match=f'{field} must be between'):
            SourceViewerContextWindowConfig(
                min_blocks=5,
                max_blocks=20,
                **{
                    key: 20
                    for key in ('fallback_blocks', 'pdf_same_page_blocks', 'word_section_blocks')
                    if key != field
                },
                **{field: 21},
            )
