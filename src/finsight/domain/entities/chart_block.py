"""Chart block entity for structured answers (issue #561)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ._answer_block_citations import citation_dicts

if TYPE_CHECKING:
    from finsight.domain.value_objects.citation import Citation

    from ._answer_block_type import BlockType


@dataclass(frozen=True, slots=True)
class ChartBlock:
    """A chart block with chart spec and series data."""

    chart_id: str
    spec: dict[str, Any]
    series: list[dict[str, Any]]
    variance_rows: list[dict[str, Any]] = field(default_factory=list)
    export_metadata: dict[str, Any] | None = None
    citations: list[Citation] = field(default_factory=list)
    block_type: BlockType = 'chart'

    def to_dict(self) -> dict[str, Any]:
        return {
            'block_type': self.block_type,
            'chart_id': self.chart_id,
            'spec': self.spec,
            'series': self.series,
            'variance_rows': self.variance_rows,
            'export_metadata': self.export_metadata,
            'citations': citation_dicts(self.citations),
        }
