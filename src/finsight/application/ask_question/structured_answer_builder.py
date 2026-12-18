"""Structured answer block construction for the ask-question flow (issue #561).

Data is prepared from KPI/chart/document sources before generation; the LLM
only writes explanatory text with citations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeVar, cast

from finsight.application._step_span import run_traced_step
from finsight.core.config import Config
from finsight.core.types import CompanyId
from finsight.domain.entities.answer import AnswerBlock, TextBlock
from finsight.domain.ports.chart_port import ChartPort
from finsight.domain.ports.document_table_port import DocumentTablePort
from finsight.domain.ports.kpi_port import KpiPort
from finsight.domain.value_objects.citation import Citation

from ._structured_answer_keywords import CHART_KEYWORDS, KPI_KEYWORDS
from ._structured_chart_blocks import build_chart_blocks
from ._structured_cited_tables import build_cited_table_blocks
from ._structured_kpi_blocks import build_kpi_table_blocks

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from finsight.domain.ports.tracing_port import TracingPort

_T = TypeVar('_T')


def _extract_kpi_codes(understand_result: dict[str, Any], question: str) -> list[str]:
    """Use explicit codes when present, else match question keywords."""
    codes = understand_result.get('kpi_codes')
    if codes:
        return list(codes)
    lowered = question.lower()
    return [
        code for code, keywords in KPI_KEYWORDS.items() if any(kw in lowered for kw in keywords)
    ]


def _extract_chart_ids(understand_result: dict[str, Any], question: str) -> list[str]:
    """Use explicit chart ids when present, else match question keywords."""
    chart_ids = understand_result.get('chart_ids')
    if chart_ids:
        return list(chart_ids)
    lowered = question.lower()
    return [
        chart_id
        for chart_id, keywords in CHART_KEYWORDS.items()
        if any(kw in lowered for kw in keywords)
    ]


class StructuredAnswerBuilder:
    """Builds structured answer blocks from backend data sources."""

    def __init__(
        self,
        *,
        config: Config,
        kpi_port: KpiPort,
        chart_port: ChartPort,
        table_port: DocumentTablePort,
        tracing: TracingPort | None = None,
    ) -> None:
        self._config = config
        self._kpi_port = kpi_port
        self._chart_port = chart_port
        self._table_port = table_port
        self._tracing = tracing

    def _enabled(self) -> bool:
        question_flow = getattr(self._config, 'question_flow', None)
        return bool(question_flow and getattr(question_flow, 'structured_blocks_enabled', False))

    async def _traced(
        self, step: str, company_id: CompanyId, fetch: Callable[[], Awaitable[list[_T]]]
    ) -> list[_T]:
        if self._tracing is None:
            return await fetch()
        return cast('list[_T]', await run_traced_step(self._tracing, company_id, step, fetch))

    def _extract_kpi_codes(self, understand_result: dict[str, Any], question: str) -> list[str]:
        """Expose keyword extraction as a method for direct unit testing."""
        return _extract_kpi_codes(understand_result, question)

    def _extract_chart_ids(self, understand_result: dict[str, Any], question: str) -> list[str]:
        """Expose chart-id extraction as a method for direct unit testing."""
        return _extract_chart_ids(understand_result, question)

    async def _build_kpi_table_blocks(
        self,
        *,
        company_id: CompanyId,
        kpi_codes: list[str],
        citations: list[Citation],
    ) -> list[AnswerBlock]:
        """Build KPI table blocks from explicit codes."""
        return await build_kpi_table_blocks(self._kpi_port, company_id, kpi_codes, citations)

    async def _build_chart_blocks(
        self,
        *,
        company_id: CompanyId,
        chart_ids: list[str],
        citations: list[Citation],
    ) -> list[AnswerBlock]:
        """Build chart blocks from explicit chart ids."""
        return await build_chart_blocks(self._chart_port, company_id, chart_ids, citations)

    async def _kpi_blocks(
        self,
        company_id: CompanyId,
        understand_result: dict[str, Any],
        question: str,
        citations: list[Citation],
    ) -> list[AnswerBlock]:
        codes = self._extract_kpi_codes(understand_result, question)
        if not codes:
            return []
        return await self._traced(
            'build_kpi_tables',
            company_id,
            lambda: self._build_kpi_table_blocks(
                company_id=company_id, kpi_codes=codes, citations=citations
            ),
        )

    async def _chart_blocks(
        self,
        company_id: CompanyId,
        understand_result: dict[str, Any],
        question: str,
        citations: list[Citation],
    ) -> list[AnswerBlock]:
        chart_ids = self._extract_chart_ids(understand_result, question)
        if not chart_ids:
            return []
        return await self._traced(
            'build_charts',
            company_id,
            lambda: self._build_chart_blocks(
                company_id=company_id, chart_ids=chart_ids, citations=citations
            ),
        )

    async def _cited_table_blocks(
        self, company_id: CompanyId, citations: list[Citation]
    ) -> list[AnswerBlock]:
        return await self._traced(
            'build_cited_tables',
            company_id,
            lambda: build_cited_table_blocks(self._table_port, company_id, citations),
        )

    async def build_blocks(
        self,
        company_id: CompanyId,
        question: str,
        understand_result: dict[str, Any],
        citations: list[Citation],
        candidates: list[Any],
    ) -> list[AnswerBlock]:
        """Build all blocks; the first text block is reserved for LLM prose."""
        blocks: list[AnswerBlock] = [TextBlock(text='', citations=citations)]
        if not self._enabled():
            return blocks
        blocks.extend(await self._kpi_blocks(company_id, understand_result, question, citations))
        blocks.extend(await self._chart_blocks(company_id, understand_result, question, citations))
        blocks.extend(await self._cited_table_blocks(company_id, citations))
        return blocks


async def structure_answer(
    *,
    config: Config,
    company_id: CompanyId,
    question: str,
    understand_result: dict[str, Any],
    citations: list[Citation],
    candidates: list[Any],
    kpi_port: KpiPort,
    chart_port: ChartPort,
    table_port: DocumentTablePort,
    tracing: TracingPort | None = None,
) -> list[AnswerBlock]:
    """Entry point used by the ask-question flow after evidence checking."""
    builder = StructuredAnswerBuilder(
        config=config,
        kpi_port=kpi_port,
        chart_port=chart_port,
        table_port=table_port,
        tracing=tracing,
    )
    return await builder.build_blocks(
        company_id, question, understand_result, citations, candidates
    )
