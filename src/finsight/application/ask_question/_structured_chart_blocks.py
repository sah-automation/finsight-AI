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


def _has_real_data(chart_data: dict[str, Any]) -> bool:
    """Return True only when the backend supplied a usable series.

    An empty ``datasets`` list is a normal ADR-0010 response meaning
    ``insufficient_data``. It must not be wrapped into a rendered chart block:
    the client is never allowed to invent a chart payload.
    """
    return any(
        dataset.get('data') or dataset.get('points') for dataset in chart_data.get('datasets', [])
    )


def _build_one(
    chart_id: str, chart_data: dict[str, Any], citations: Sequence[Citation]
) -> ChartBlock:
    """Wrap chart-port data in a cited ChartBlock without changing any point.

    Point-level ``computation_status`` and ``source_citations`` come from the
    Phase 2 store. Missing values stay missing; inventing ``computed`` or a
    citation here would claim provenance the backend never supplied.
    """
    series = chart_data.get('datasets', [])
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
    """Query chart specs; a failed or empty chart is logged and skipped."""
    blocks: list[AnswerBlock] = []
    for chart_id in chart_ids:
        try:
            chart_data = await chart_port.get(company_id, chart_id)
            if chart_data and _has_real_data(chart_data):
                blocks.append(_build_one(chart_id, chart_data, citations))
        except Exception as exc:
            _LOGGER.warning('Failed to build chart block for %s: %s', chart_id, exc, exc_info=True)
    return blocks
