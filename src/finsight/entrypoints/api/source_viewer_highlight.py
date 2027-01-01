"""Highlight contract model for source-viewer v1 responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, model_validator

from .source_viewer_table import _FORBIDDEN, HighlightRegion


class SourceViewerHighlight(BaseModel):
    """Highlight range: text offsets or a zero-length table region ref."""

    model_config = _FORBIDDEN

    highlight_type: Literal['text', 'table']
    start_char: int
    end_char: int
    table_id: str | None
    region: HighlightRegion | None
    row_index: int | None
    col_index: int | None

    @model_validator(mode='after')
    def _check_discriminator(self) -> SourceViewerHighlight:
        if self.start_char < 0 or self.end_char < 0:
            raise ValueError('highlight offsets must be non-negative')
        if self.highlight_type == 'text':
            if self.start_char >= self.end_char:
                raise ValueError('text highlight requires valid start_char/end_char')
            if any(
                value is not None
                for value in (self.table_id, self.region, self.row_index, self.col_index)
            ):
                raise ValueError('text highlight cannot carry table fields')
        else:
            if self.start_char != self.end_char:
                raise ValueError('table highlight must be zero-length (start_char == end_char)')
            if not self.table_id or self.region is None:
                raise ValueError('table highlight requires table_id and region')
            if self.region == 'row' and self.row_index is None:
                raise ValueError('row highlight requires row_index')
            if self.region in {'header', 'note'} and self.row_index is not None:
                raise ValueError('header/note highlight must have row_index=null')
            if self.region == 'note' and self.col_index is not None:
                raise ValueError('note highlight must have col_index=null')
            if self.row_index is not None and self.row_index < 0:
                raise ValueError('row_index must be non-negative')
            if self.col_index is not None and self.col_index < 0:
                raise ValueError('col_index must be non-negative')
        return self


__all__ = ['SourceViewerHighlight']
