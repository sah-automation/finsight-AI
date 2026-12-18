"""Build KPI-backed table blocks for structured answers (issue #561)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from finsight.domain.entities.answer import AnswerBlock
from finsight.domain.entities.table_block import TableBlock
from finsight.domain.services._kpi_display_label import apply_display_labels

from ._structured_answer_keywords import KPI_DISPLAY_NAMES

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId
    from finsight.domain.ports.kpi_port import KpiPort
    from finsight.domain.value_objects.citation import Citation

_HEADERS = ['Period', 'Value', 'Status', 'Currency', 'Units', 'Label']


def _table_rows(rows: Sequence[dict[str, Any]]) -> list[list[str]]:
    """Render KPI rows into the block's string matrix."""
    table_rows: list[list[str]] = []
    for row in rows:
        table_rows.append(
            [
                row.get('chart_period') or row.get('period', ''),
                str(row.get('value', '')),
                row.get('computation_status', ''),
                row.get('currency', ''),
                row.get('units', ''),
                row.get('display_label', ''),
            ]
        )
    return table_rows


def _group_rows(rows: Sequence[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group labelled KPI rows by their code, sorted by period."""
    by_code: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        code = row.get('kpi_code')
        if code:
            by_code.setdefault(code, []).append(row)
    for code_rows in by_code.values():
        code_rows.sort(key=lambda r: r.get('period', ''))
    return by_code


def _block_for_code(
    code: str, rows: Sequence[dict[str, Any]], citations: Sequence[Citation]
) -> TableBlock | None:
    """Build one block for a KPI code; latest period becomes the highlighted row."""
    table_rows = _table_rows(rows)
    if not table_rows:
        return None
    display = KPI_DISPLAY_NAMES.get(code, code)
    return TableBlock(
        title=f'{display} ({code})',
        headers=list(_HEADERS),
        rows=table_rows,
        units=rows[0].get('units') if rows else None,
        currency=rows[0].get('currency') if rows else None,
        period=rows[-1].get('period') if rows else None,
        highlighted_row=len(table_rows) - 1,
        citations=list(citations[:1]),
        source_table_id=f'kpi:{code}',
    )


async def build_kpi_table_blocks(
    kpi_port: KpiPort,
    company_id: CompanyId,
    kpi_codes: Sequence[str],
    citations: Sequence[Citation],
) -> list[AnswerBlock]:
    """Query the KPI store and build one table block per returned code."""
    kpi_rows = await kpi_port.list(company_id, list(kpi_codes))
    if not kpi_rows:
        return []
    blocks: list[AnswerBlock] = []
    for code, rows in _group_rows(apply_display_labels(kpi_rows)).items():
        block = _block_for_code(code, rows, citations)
        if block is not None:
            blocks.append(block)
    return blocks
