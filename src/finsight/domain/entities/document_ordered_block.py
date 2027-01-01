"""Domain entity for one ordered block of a document version."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from finsight.core.types import CompanyId

BlockType = Literal['paragraph', 'heading', 'table']
_VALID_TYPES = frozenset({'paragraph', 'heading', 'table'})
_MAX_HEADING_LEVEL = 3


@dataclass(frozen=True)
class DocumentOrderedBlock:
    """A positioned paragraph, heading, or zero-length table reference.

    ``start_char`` and ``end_char`` are UTF-16 offsets over the full viewer
    text (all text blocks joined with ``"\\n"``). A table reference has
    ``start_char == end_char`` at the start offset of the next text block (or
    the end of viewer text) and contributes no characters or separators.
    ``chunk_body_start``/``chunk_body_end`` are offsets inside the chunk body
    for text blocks; table references instead carry ``table_id`` and the
    covered ``table_row_start``/``table_row_end`` range.
    """

    company_id: CompanyId
    version_id: str
    block_order: int
    block_type: BlockType
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    document_id: str = ''
    text: str | None = None
    heading_level: int | None = None
    start_char: int | None = None
    end_char: int | None = None
    table_id: str | None = None
    table_row_start: int | None = None
    table_row_end: int | None = None
    page_number: int | None = None
    chunk_id: str | None = None
    chunk_body_start: int | None = None
    chunk_body_end: int | None = None
    first_block_order: int | None = None
    last_block_order: int | None = None
    section_heading: str | None = None
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.block_type not in _VALID_TYPES:
            raise ValueError(f'Unknown ordered block type: {self.block_type}')
        if self.block_order < 0:
            raise ValueError('block_order must be non-negative')
        if self.heading_level is not None and not 1 <= self.heading_level <= _MAX_HEADING_LEVEL:
            raise ValueError('heading_level must be between 1 and 3')
        if self.block_type == 'table':
            if not self.table_id:
                raise ValueError('table block requires table_id')
            if self.start_char is None or self.end_char is None:
                raise ValueError('table block requires start_char and end_char')
            if self.start_char != self.end_char or self.start_char < 0:
                raise ValueError('table block ref must be zero-length at a non-negative offset')
        elif self.block_type in {'paragraph', 'heading'}:
            if self.start_char is None or self.end_char is None:
                raise ValueError('text block requires start_char and end_char')
            if self.start_char < 0 or self.end_char < self.start_char:
                raise ValueError('text block has invalid start_char/end_char')
            if self.block_type == 'heading' and self.heading_level is None:
                raise ValueError('heading block requires heading_level')


__all__ = ['BlockType', 'DocumentOrderedBlock']
