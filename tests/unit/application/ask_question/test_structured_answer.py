"""Unit tests for structured answer block construction."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from finsight.application.ask_question.structured_answer_builder import (
    StructuredAnswerBuilder,
    structure_answer,
)
from finsight.core.config import Config
from finsight.core.types import CompanyId
from finsight.domain.entities.answer import ChartBlock, TableBlock, TextBlock
from finsight.domain.ports.chart_port import ChartPort
from finsight.domain.ports.document_table_port import DocumentTablePort
from finsight.domain.ports.kpi_port import KpiPort


class TestStructuredAnswerBuilder:
    """Tests for StructuredAnswerBuilder."""

    @pytest.fixture
    def mock_config(self) -> Config:
        config = MagicMock(spec=Config)
        config.question_flow = MagicMock()
        config.question_flow.structured_blocks_enabled = True
        return config

    @pytest.fixture
    def mock_kpi_port(self) -> AsyncMock:
        return AsyncMock(spec=KpiPort)

    @pytest.fixture
    def mock_chart_port(self) -> AsyncMock:
        return AsyncMock(spec=ChartPort)

    @pytest.fixture
    def mock_table_port(self) -> AsyncMock:
        return AsyncMock(spec=DocumentTablePort)

    @pytest.fixture
    def builder(
        self,
        mock_config: Config,
        mock_kpi_port: AsyncMock,
        mock_chart_port: AsyncMock,
        mock_table_port: AsyncMock,
    ) -> StructuredAnswerBuilder:
        return StructuredAnswerBuilder(
            config=mock_config,
            kpi_port=mock_kpi_port,
            chart_port=mock_chart_port,
            table_port=mock_table_port,
            tracing=None,
        )

    @pytest.mark.asyncio
    async def test_build_blocks_disabled(
        self,
        builder: StructuredAnswerBuilder,
        mock_config: Config,
    ) -> None:
        """Test that blocks are not built when feature is disabled."""
        mock_config.question_flow.structured_blocks_enabled = False

        blocks = await builder.build_blocks(
            company_id=CompanyId('test-company'),
            question='What is revenue?',
            understand_result={},
            citations=[],
            candidates=[],
        )

        # Should only have the text block
        assert len(blocks) == 1
        assert isinstance(blocks[0], TextBlock)

    @pytest.mark.asyncio
    async def test_build_blocks_extracts_kpi_codes(
        self,
        builder: StructuredAnswerBuilder,
        mock_kpi_port: AsyncMock,
    ) -> None:
        """Test KPI code extraction from question."""
        mock_kpi_port.list.return_value = [
            {
                'kpi_code': 'revenue',
                'period': '2024-Q1',
                'chart_period': '2024-Q1',
                'value': '1000000',
                'computation_status': 'computed',
                'currency': 'USD',
                'units': 'thousands',
                'document_version_id': 'v1',
            }
        ]

        blocks = await builder.build_blocks(
            company_id=CompanyId('test-company'),
            question='What was revenue in FY2025?',
            understand_result={},
            citations=[],
            candidates=[],
        )

        # Should have text block + table block for revenue
        assert len(blocks) == 2
        assert isinstance(blocks[0], TextBlock)
        assert isinstance(blocks[1], TableBlock)
        assert blocks[1].source_table_id == 'kpi:revenue'

    @pytest.mark.asyncio
    async def test_build_blocks_extracts_chart_ids(
        self,
        builder: StructuredAnswerBuilder,
        mock_chart_port: AsyncMock,
    ) -> None:
        """Test chart ID extraction from question."""
        mock_chart_port.get.return_value = {
            'labels': ['Q1', 'Q2'],
            'datasets': [
                {
                    'label': 'Revenue',
                    'data': ['100', '120'],
                    'points': [
                        {'value': '100', 'computation_status': 'computed'},
                        {'value': '120', 'computation_status': 'computed'},
                    ],
                }
            ],
            'variance_rows': [],
            'reason': 'test',
            'export': {},
        }

        blocks = await builder.build_blocks(
            company_id=CompanyId('test-company'),
            question='Show me revenue trend',
            understand_result={},
            citations=[],
            candidates=[],
        )

        # Should have text block + chart block
        assert len(blocks) == 2
        assert isinstance(blocks[0], TextBlock)
        assert isinstance(blocks[1], ChartBlock)
        assert blocks[1].chart_id == 'revenue_trend'

    @pytest.mark.asyncio
    async def test_build_kpi_table_blocks(
        self,
        builder: StructuredAnswerBuilder,
        mock_kpi_port: AsyncMock,
    ) -> None:
        """Test KPI table block construction."""
        mock_kpi_port.list.return_value = [
            {
                'kpi_code': 'revenue',
                'period': '2024-Q1',
                'chart_period': '2024-Q1',
                'value': '1000000',
                'computation_status': 'computed',
                'currency': 'USD',
                'units': 'thousands',
                'document_version_id': 'v1',
            },
            {
                'kpi_code': 'revenue',
                'period': '2024-Q2',
                'chart_period': '2024-Q2',
                'value': '1200000',
                'computation_status': 'computed',
                'currency': 'USD',
                'units': 'thousands',
                'document_version_id': 'v2',
            },
        ]

        blocks = await builder._build_kpi_table_blocks(
            company_id=CompanyId('test-company'),
            kpi_codes=['revenue'],
            citations=[],
        )

        assert len(blocks) == 1
        assert isinstance(blocks[0], TableBlock)
        assert blocks[0].title == 'Revenue (revenue)'
        assert len(blocks[0].rows) == 2
        assert blocks[0].headers == ['Period', 'Value', 'Status', 'Currency', 'Units', 'Label']

    @pytest.mark.asyncio
    async def test_build_chart_blocks(
        self,
        builder: StructuredAnswerBuilder,
        mock_chart_port: AsyncMock,
    ) -> None:
        """Test chart block construction."""
        mock_chart_port.get.return_value = {
            'labels': ['Q1', 'Q2'],
            'datasets': [{'label': 'Revenue', 'data': [100, 120]}],
            'variance_rows': [],
            'reason': 'test',
            'export': {},
        }

        blocks = await builder._build_chart_blocks(
            company_id=CompanyId('test-company'),
            chart_ids=['revenue_trend'],
            citations=[],
        )

        assert len(blocks) == 1
        assert isinstance(blocks[0], ChartBlock)
        assert blocks[0].chart_id == 'revenue_trend'
        assert blocks[0].spec['chart_id'] == 'revenue_trend'

    @pytest.mark.asyncio
    async def test_extract_kpi_codes_from_understand_result(
        self,
        builder: StructuredAnswerBuilder,
    ) -> None:
        """Test KPI code extraction from understand result."""
        understand_result = {'kpi_codes': ['revenue', 'gross_margin']}
        codes = builder._extract_kpi_codes(understand_result, 'question')
        assert codes == ['revenue', 'gross_margin']

    @pytest.mark.asyncio
    async def test_extract_chart_ids_from_understand_result(
        self,
        builder: StructuredAnswerBuilder,
    ) -> None:
        """Test chart ID extraction from understand result."""
        understand_result = {'chart_ids': ['revenue_trend', 'margin_trend']}
        chart_ids = builder._extract_chart_ids(understand_result, 'question')
        assert chart_ids == ['revenue_trend', 'margin_trend']


class TestStructureAnswer:
    """Tests for structure_answer main entry point."""

    @pytest.mark.asyncio
    async def test_structure_answer_integration(
        self,
    ) -> None:
        """Test the main structure_answer function."""
        config = MagicMock(spec=Config)
        config.question_flow = MagicMock()
        config.question_flow.structured_blocks_enabled = True

        mock_kpi_port = AsyncMock(spec=KpiPort)
        mock_kpi_port.list.return_value = []
        mock_chart_port = AsyncMock(spec=ChartPort)
        mock_chart_port.get.return_value = {}
        mock_table_port = AsyncMock(spec=DocumentTablePort)
        mock_table_port.list_tables_for_citation.return_value = []

        blocks = await structure_answer(
            config=config,
            company_id=CompanyId('test-company'),
            question='What is revenue?',
            understand_result={},
            citations=[],
            candidates=[],
            kpi_port=mock_kpi_port,
            chart_port=mock_chart_port,
            table_port=mock_table_port,
            tracing=None,
        )

        assert len(blocks) == 1
        assert isinstance(blocks[0], TextBlock)
