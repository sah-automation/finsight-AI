"""Table block entity for structured answers (issue #561)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ._answer_block_citations import citation_dicts

if TYPE_CHECKING:
    from finsight.domain.value_objects.citation import Citation

    from ._answer_block_type import BlockType


@dataclass(frozen=True, slots=True)
class TableBlock:
    """A table block with structured data and citations."""

    title: str
    headers: list[str]
    rows: list[list[str]]
    units: str | None = None
    currency: str | None = None
    period: str | None = None
    highlighted_row: int | None = None
    citations: list[Citation] = field(default_factory=list)
    source_table_id: str | None = None
    block_type: BlockType = 'table'

    def to_dict(self) -> dict[str, Any]:
        return {
            'block_type': self.block_type,
            'title': self.title,
            'headers': self.headers,
            'rows': self.rows,
            'units': self.units,
            'currency': self.currency,
            'period': self.period,
            'highlighted_row': self.highlighted_row,
            'citations': citation_dicts(self.citations),
            'source_table_id': self.source_table_id,
        }
