"""Version 1 response contracts for the source viewer endpoints.

The v1 contract is explicit and closed (``additionalProperties: false``):
no legacy aliases, nested payload keys, HTML, or identity/telemetry fields.

Offsets are absolute UTF-16 code-unit offsets over the normalized source text
(``\\n`` line endings, no trimming). Table highlights use ``highlight_type``
and ``region``; ``row_index`` is relative to the windowed ``rows`` sent.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ColumnType = Literal['text', 'number', 'percent', 'currency', 'date']
NeedsReviewReason = Literal[
    'units_missing', 'currency_missing', 'low_confidence', 'table_ambiguous'
]
HighlightRegion = Literal['header', 'row', 'note']

_FORBIDDEN = ConfigDict(extra='forbid')


def _utf16_len(value: str) -> int:
    """Length in UTF-16 code units (matches browser string offsets)."""
    return len(value.encode('utf-16-le')) // 2


class SourceViewerParagraphBlock(BaseModel):
    """A normalized text paragraph with absolute UTF-16 offsets."""

    model_config = _FORBIDDEN

    block_type: Literal['paragraph']
    text: str
    start_char: int
    end_char: int

    @model_validator(mode='after')
    def _check_offsets(self) -> SourceViewerParagraphBlock:
        if self.start_char < 0 or self.end_char != self.start_char + _utf16_len(self.text):
            raise ValueError('paragraph offsets must match UTF-16 text length')
        return self


class SourceViewerTableBlockRef(BaseModel):
    """Reference from the ordered block stream to a table in ``tables``."""

    model_config = _FORBIDDEN

    block_type: Literal['table']
    table_id: str
    start_char: int | None = None
    end_char: int | None = None


SourceViewerBlock = Annotated[
    SourceViewerParagraphBlock | SourceViewerTableBlockRef,
    Field(discriminator='block_type'),
]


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


class SourceViewerHighlight(BaseModel):
    """Highlight range: text offsets or a table region."""

    model_config = _FORBIDDEN

    highlight_type: Literal['text', 'table']
    start_char: int | None
    end_char: int | None
    table_id: str | None
    region: HighlightRegion | None
    row_index: int | None
    col_index: int | None

    @model_validator(mode='after')
    def _check_discriminator(self) -> SourceViewerHighlight:
        if self.highlight_type == 'text':
            if (
                self.start_char is None
                or self.end_char is None
                or self.start_char < 0
                or self.start_char >= self.end_char
            ):
                raise ValueError('text highlight requires valid start_char/end_char')
            if any(
                value is not None
                for value in (self.table_id, self.region, self.row_index, self.col_index)
            ):
                raise ValueError('text highlight cannot carry table fields')
        else:
            if not self.table_id or self.region is None:
                raise ValueError('table highlight requires table_id and region')
            if self.start_char is not None or self.end_char is not None:
                raise ValueError('table highlight cannot carry text offsets')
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


class SourceViewerResponse(BaseModel):
    """Version 1 payload returned by ``GET .../source``."""

    model_config = _FORBIDDEN

    schema_version: Literal[1]
    status: Literal['available']
    document_id: str
    document_title: str | None
    document_version: str
    version_number: int | None
    page_number: int | None
    page_count: int | None
    sheet_name: str | None
    category: str | None
    period: str | None
    document_status: Literal['draft', 'final'] | None
    needs_review: bool
    needs_review_reason: NeedsReviewReason | None
    newer_version_available: bool
    newer_version_id: str | None
    original_available: bool
    citation_locator: str | None
    blocks: list[SourceViewerBlock]
    tables: list[SourceViewerTable]
    highlight: SourceViewerHighlight | None

    @model_validator(mode='after')
    def _check_integrity(self) -> SourceViewerResponse:
        if (
            self.page_number is not None
            and self.page_count is not None
            and not 1 <= self.page_number <= self.page_count
        ):
            raise ValueError('invalid page_number/page_count')
        table_ids = [table.table_id for table in self.tables]
        if len(table_ids) != len(set(table_ids)):
            raise ValueError('table_id must be unique')
        refs = [
            block.table_id for block in self.blocks if isinstance(block, SourceViewerTableBlockRef)
        ]
        if len(refs) != len(set(refs)) or set(refs) != set(table_ids):
            raise ValueError('every table must be referenced exactly once by blocks')
        table_by_id = {table.table_id: table for table in self.tables}
        if self.highlight is not None:
            self._check_highlight(table_by_id)
        return self

    def _check_highlight(self, table_by_id: dict[str, SourceViewerTable]) -> None:
        highlight = self.highlight
        if highlight is None:
            return
        if highlight.highlight_type == 'text':
            if highlight.end_char is None:
                raise ValueError('text highlight requires end_char')
            paragraph_lengths = [
                _utf16_len(block.text)
                for block in self.blocks
                if isinstance(block, SourceViewerParagraphBlock)
            ]
            total = sum(paragraph_lengths)
            if highlight.end_char > total:
                raise ValueError('text highlight exceeds normalized source text')
            return
        table = table_by_id.get(highlight.table_id or '')
        if table is None:
            raise ValueError('highlight references an unknown table')
        width = len(table.headers)
        if highlight.col_index is not None and highlight.col_index >= width:
            raise ValueError('col_index outside header window')
        if highlight.region == 'row':
            if highlight.row_index is None or highlight.row_index >= len(table.rows):
                raise ValueError('row_index outside row window')
        elif highlight.region == 'header':
            if not table.headers:
                raise ValueError('header highlight on empty table')
        elif highlight.region == 'note' and not table.notes:
            raise ValueError('note highlight on table without notes')


class SourceViewerNotAvailableResponse(BaseModel):
    """Non-leaking 404 response for missing, unauthorized or tampered sources."""

    model_config = _FORBIDDEN

    status: Literal['not_available'] = 'not_available'


class SourceViewerServiceUnavailableResponse(BaseModel):
    """503 response for database or storage failures."""

    model_config = _FORBIDDEN

    status: Literal['unavailable'] = 'unavailable'


class SourceViewerBusyResponse(BaseModel):
    """429 response when the service is busy."""

    model_config = _FORBIDDEN

    status: Literal['busy'] = 'busy'


class SourceViewerOriginalResponse(BaseModel):
    """Short-lived signed original-document link response."""

    model_config = _FORBIDDEN

    status: Literal['available']
    original_available: Literal[True]
    original_link: str
    expires_at: str


__all__ = [
    'NeedsReviewReason',
    'SourceViewerBlock',
    'SourceViewerBusyResponse',
    'SourceViewerHighlight',
    'SourceViewerNotAvailableResponse',
    'SourceViewerOriginalResponse',
    'SourceViewerParagraphBlock',
    'SourceViewerResponse',
    'SourceViewerServiceUnavailableResponse',
    'SourceViewerTable',
    'SourceViewerTableBlockRef',
]
