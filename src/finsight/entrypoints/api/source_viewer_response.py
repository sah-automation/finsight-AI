"""Version 1 response contracts for the source viewer endpoints.

The v1 contract is explicit and closed (``additionalProperties: false``):
no legacy aliases, nested payload keys, HTML, or identity/telemetry fields.

Offsets are absolute UTF-16 code-unit offsets over the normalized viewer text
(all text blocks joined with ``\\n``; table refs contribute zero characters).
Table refs and table highlights are zero-length at the table's position in the
block stream. ``highlight`` is the primary entry of ``highlights``; every entry
in ``highlights`` is validated, so a cited span crossing a table is emitted as
one entry per touched text block plus one entry per touched table row.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from ._source_viewer_block_offsets import block_offset_maps, utf16_len
from .source_viewer_highlight import SourceViewerHighlight
from .source_viewer_table import (
    _FORBIDDEN,
    ColumnType,
    HighlightRegion,
    NeedsReviewReason,
    SourceViewerTable,
)

_utf16_len = utf16_len


class SourceViewerHeadingBlock(BaseModel):
    """A styled/structured heading in the ordered block stream (levels 1-3)."""

    model_config = _FORBIDDEN

    block_type: Literal['heading']
    level: Literal[1, 2, 3]
    text: str
    start_char: int
    end_char: int

    @model_validator(mode='after')
    def _check_offsets(self) -> SourceViewerHeadingBlock:
        if self.start_char < 0 or self.end_char != self.start_char + _utf16_len(self.text):
            raise ValueError('heading offsets must match UTF-16 text length')
        return self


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
    """Zero-length reference from the ordered block stream to a table in ``tables``."""

    model_config = _FORBIDDEN

    block_type: Literal['table']
    table_id: str
    start_char: int
    end_char: int

    @model_validator(mode='after')
    def _check_zero_length(self) -> SourceViewerTableBlockRef:
        if self.start_char < 0 or self.start_char != self.end_char:
            raise ValueError('table ref must be zero-length (start_char == end_char)')
        return self


SourceViewerTextBlock = Annotated[
    SourceViewerHeadingBlock | SourceViewerParagraphBlock,
    Field(discriminator='block_type'),
]

SourceViewerBlock = Annotated[
    SourceViewerHeadingBlock | SourceViewerParagraphBlock | SourceViewerTableBlockRef,
    Field(discriminator='block_type'),
]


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
    highlights: list[SourceViewerHighlight]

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
        text_ranges, table_refs = block_offset_maps(self.blocks)
        if self.highlight is None:
            if self.highlights:
                raise ValueError('primary highlight must match the first highlights entry')
        elif not self.highlights or self.highlight != self.highlights[0]:
            raise ValueError('primary highlight must match the first highlights entry')
        table_by_id = {table.table_id: table for table in self.tables}
        for entry in self.highlights:
            self._check_highlight(entry, text_ranges, table_refs, table_by_id)
        return self

    def _check_highlight(
        self,
        highlight: SourceViewerHighlight,
        text_ranges: list[tuple[int, int]],
        table_refs: dict[str, int],
        table_by_id: dict[str, SourceViewerTable],
    ) -> None:
        if highlight.highlight_type == 'text':
            if any(
                start <= highlight.start_char < highlight.end_char <= end
                for start, end in text_ranges
            ):
                return
            raise ValueError('text highlight exceeds normalized source text')
        table = table_by_id.get(highlight.table_id or '')
        if table is None:
            raise ValueError('highlight references an unknown table')
        if table_refs.get(table.table_id) != highlight.start_char:
            raise ValueError('table highlight offsets must equal the table ref position')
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
    'ColumnType',
    'HighlightRegion',
    'NeedsReviewReason',
    'SourceViewerBlock',
    'SourceViewerBusyResponse',
    'SourceViewerHeadingBlock',
    'SourceViewerHighlight',
    'SourceViewerNotAvailableResponse',
    'SourceViewerOriginalResponse',
    'SourceViewerParagraphBlock',
    'SourceViewerResponse',
    'SourceViewerServiceUnavailableResponse',
    'SourceViewerTable',
    'SourceViewerTableBlockRef',
    'SourceViewerTextBlock',
]
