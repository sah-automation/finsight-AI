"""Table and shared vocabulary models for the source-viewer v1 contract."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

ColumnType = Literal['text', 'number', 'percent', 'currency', 'date']
NeedsReviewReason = Literal[
    'units_missing', 'currency_missing', 'low_confidence', 'table_ambiguous'
]
HighlightRegion = Literal['header', 'row', 'note']

_FORBIDDEN = ConfigDict(extra='forbid')


class SourceViewerTable(BaseModel):
    """A normalized, windowed table with column types and review metadata."""

    model_config = _FORBIDDEN

    table_id: str
    headers: list[str]
    rows: list[list[str]]
    column_types: list[ColumnType]
    notes: list[str]
    title: str | None
    units: str | None
    currency: str | None
    needs_review: bool
    needs_review_reason: NeedsReviewReason | None
    row_offset: int
    total_rows: int
    rows_truncated: bool
    page_number: int | None = None
    page_count: int | None = None
    sheet_name: str | None = None

    @model_validator(mode='after')
    def _check_shape(self) -> SourceViewerTable:
        width = len(self.headers)
        if len(self.column_types) != width:
            raise ValueError('column_types must have the same length as headers')
        if any(len(row) != width for row in self.rows):
            raise ValueError('every row must have the same length as headers')
        if self.row_offset < 0 or self.total_rows < len(self.rows):
            raise ValueError('invalid table row window')
        if self.rows_truncated != (self.row_offset + len(self.rows) < self.total_rows):
            raise ValueError('rows_truncated must match the row window')
        return self


__all__ = [
    '_FORBIDDEN',
    'ColumnType',
    'HighlightRegion',
    'NeedsReviewReason',
    'SourceViewerTable',
]
