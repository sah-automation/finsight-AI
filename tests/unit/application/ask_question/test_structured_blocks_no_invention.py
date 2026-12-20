"""Structured blocks must never invent data the backend did not provide.

These tests pin the rules from the plan: charts only from a real Phase 2
payload, the client/LLM never invents figures, and missing values stay missing.
"""

from __future__ import annotations

from typing import Any

import pytest

from finsight.application.ask_question._structured_chart_blocks import build_chart_blocks
from finsight.application.ask_question._structured_cited_tables import build_cited_table_blocks
from finsight.core.types import CompanyId
from finsight.domain.entities.answer import ChartBlock, TableBlock
from finsight.domain.entities.document_table import DocumentTable
from finsight.domain.value_objects.citation import Citation

COMPANY = CompanyId('company-a')
CITATION = Citation(document_id='doc-1', document_version='v1', chunk_id='c1', table_id='t1')


class _ChartPort:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    async def get(self, company_id: Any, chart_id: Any) -> dict[str, Any]:
        return self._payload


class _TablePort:
    def __init__(self, tables: list[Any]) -> None:
        self._tables = tables

    async def list_tables_for_citation(self, company_id: Any, table_ids: Any) -> list[Any]:
        return self._tables


@pytest.mark.asyncio
async def test_chart_block_does_not_fill_missing_computation_status() -> None:
    """A point with no status stays missing; the builder cannot mark it computed."""
    port = _ChartPort(
        {
            'datasets': [
                {
                    'label': 'Revenue',
                    'points': [
                        {'value': '100', 'period': 'Q1', 'computation_status': None},
                        {'value': '120', 'period': 'Q2'},
                    ],
                }
            ]
        }
    )

    blocks = await build_chart_blocks(port, COMPANY, ['revenue_trend'], [CITATION])

    assert len(blocks) == 1
    assert isinstance(blocks[0], ChartBlock)
    points = blocks[0].series[0]['points']
    assert points[0]['computation_status'] is None
    assert 'computation_status' not in points[1]


@pytest.mark.asyncio
async def test_chart_block_does_not_invent_point_citations() -> None:
    """Points without source citations stay uncited even when the chart has one."""
    port = _ChartPort(
        {'datasets': [{'label': 'Revenue', 'points': [{'value': '100', 'period': 'Q1'}]}]}
    )

    blocks = await build_chart_blocks(port, COMPANY, ['revenue_trend'], [CITATION])

    assert len(blocks) == 1
    point = blocks[0].series[0]['points'][0]
    assert 'source_citations' not in point


@pytest.mark.asyncio
async def test_chart_block_skipped_when_backend_returns_no_series() -> None:
    """An empty payload is not turned into a rendered chart block."""
    port = _ChartPort({'datasets': [], 'reason': 'insufficient_data'})

    blocks = await build_chart_blocks(port, COMPANY, ['revenue_trend'], [CITATION])

    assert blocks == []


@pytest.mark.asyncio
async def test_cited_table_uses_payload_units_currency_period() -> None:
    """A cited table keeps the units/currency/period stored by ingestion."""
    table = DocumentTable(
        company_id=COMPANY,
        document_id='doc-1',
        version_id='v1',
        page=1,
        table_id='t1',
        payload={
            'headers': ['Line item', 'Q1 2026'],
            'rows': [['Revenue', '1,200,000']],
            'units': 'USD thousands',
            'currency': 'USD',
            'period': 'FY 2026',
        },
    )
    port = _TablePort([table])

    blocks = await build_cited_table_blocks(port, COMPANY, [CITATION])

    assert len(blocks) == 1
    block = blocks[0]
    assert isinstance(block, TableBlock)
    assert block.units == 'USD thousands'
    assert block.currency == 'USD'
    assert block.period == 'FY 2026'


@pytest.mark.asyncio
async def test_cited_table_skips_table_with_no_rows() -> None:
    """A malformed table with no usable rows is omitted, not rendered empty."""
    table = DocumentTable(
        company_id=COMPANY,
        document_id='doc-1',
        version_id='v1',
        page=1,
        table_id='t1',
        payload={'headers': [], 'rows': []},
    )
    port = _TablePort([table])

    blocks = await build_cited_table_blocks(port, COMPANY, [CITATION])

    assert blocks == []


@pytest.mark.asyncio
async def test_cited_table_handles_header_row_stored_in_rows() -> None:
    """A table with headers empty and labels in rows[0] is still usable."""
    table = DocumentTable(
        company_id=COMPANY,
        document_id='doc-1',
        version_id='v1',
        page=1,
        table_id='t1',
        payload={
            'headers': [],
            'rows': [['Line item', 'Amount'], ['Revenue', '100']],
        },
    )
    port = _TablePort([table])

    blocks = await build_cited_table_blocks(port, COMPANY, [CITATION])

    assert len(blocks) == 1
    block = blocks[0]
    assert isinstance(block, TableBlock)
    assert block.headers == ['Line item', 'Amount']
    assert block.rows == [['Revenue', '100']]
