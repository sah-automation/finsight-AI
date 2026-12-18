"""Build chart blocks for structured answers (issue #561)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from finsight.domain.entities.answer import AnswerBlock
from finsight.domain.entities.chart_block import ChartBlock

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId
    from finsight.domain.ports.chart_port import ChartPort
    from finsight.domain.value_objects.citation import Citation

_LOGGER = logging.getLogger(__name__)


def _prepare_points(series: list[dict[str, Any]], citations: Sequence[Citation]) -> None:
    """Ground every point with citations and a valid computation status."""
    for dataset in series:
        for point in dataset.get('points', []):
            if 'source_citations' not in point and citations:
                point['source_citations'] = [str(c) for c in citations[:2]]
            if point.get('computation_status') is None:
                point['computation_status'] = 'computed'


def _build_one(
    chart_id: str, chart_data: dict[str, Any], citations: Sequence[Citation]
) -> ChartBlock:
    """Wrap chart-port data in a cited ChartBlock."""
    series = chart_data.get('datasets', [])
    _prepare_points(series, citations)
    return ChartBlock(
        chart_id=chart_id,
        spec={
            'chart_id': chart_id,
            'chart_type': chart_data.get('chart_type'),
            'kpi_codes': chart_data.get('kpi_codes', []),
        },
        series=series,
        variance_rows=chart_data.get('variance_rows', []),
        export_metadata=chart_data.get('export'),
        citations=list(citations[:2]),
    )


async def build_chart_blocks(
    chart_port: ChartPort,
    company_id: CompanyId,
    chart_ids: Sequence[str],
    citations: Sequence[Citation],
) -> list[AnswerBlock]:
    """Query chart specs; a failed chart is logged and skipped."""
    blocks: list[AnswerBlock] = []
    for chart_id in chart_ids:
        try:
            chart_data = await chart_port.get(company_id, chart_id)
            if chart_data:
                blocks.append(_build_one(chart_id, chart_data, citations))
        except Exception as exc:
            _LOGGER.warning('Failed to build chart block for %s: %s', chart_id, exc, exc_info=True)
    return blocks
