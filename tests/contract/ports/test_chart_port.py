"""Contract tests for ChartPort interface."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from finsight.adapters.repositories.chart_adapter_dependencies import (
    ChartAdapterDependencies,
)
from finsight.adapters.repositories.postgres_chart_repository import PostgresChartRepository
from finsight.core.types import CompanyId
from finsight.domain.ports.chart_port import ChartPort


def _chart_deps(**overrides: Any) -> ChartAdapterDependencies:
    """Build chart deps with an in-memory KPI repo and series builder."""
    kpi_repo = MagicMock()
    kpi_repo.get_current = AsyncMock(
        return_value=[
            {
                'kpi_code': 'revenue',
                'period': '2024-Q1',
                'chart_period': '2024-Q1',
                'value': '1000000',
                'currency': 'USD',
                'units': 'thousands',
                'computation_status': 'computed',
            }
        ]
    )
    builder = MagicMock()
    builder.build.return_value = {
        'labels': ['2024-Q1'],
        'datasets': [
            {
                'label': 'Revenue',
                'data': [1000000],
                'points': [
                    {
                        'value': 1000000,
                        'period': '2024-Q1',
                        'computation_status': 'computed',
                    }
                ],
            }
        ],
        'variance_rows': [],
        'reason': None,
    }
    return ChartAdapterDependencies(
        chart_specs={
            'revenue_trend': {
                'chart_id': 'revenue_trend',
                'chart_type': 'trend_line',
                'kpi_codes': ['revenue'],
                'supported_periods': [4, 6, 8],
                'periods_selectable': [2, 3, 4],
                'breakdown_keys': [],
                'diverging': False,
                'polarity': 'higher_is_better',
            }
        },
        chart_series_builder=builder,
        kpi_repo=kpi_repo,
        **overrides,
    )


@pytest.fixture
def port() -> PostgresChartRepository:
    return PostgresChartRepository(config=None, deps=_chart_deps())


class TestChartPortContract:
    def test_implements_port(self, port: PostgresChartRepository) -> None:
        assert isinstance(port, ChartPort)

    @pytest.mark.asyncio
    async def test_get_returns_chart_data(self, port: PostgresChartRepository) -> None:
        result = await port.get(CompanyId('test'), 'revenue_trend')
        assert isinstance(result, dict)
        assert 'labels' in result
        assert 'datasets' in result
        assert result['chart_type'] == 'trend_line'

    @pytest.mark.asyncio
    async def test_get_accepts_overrides(self, port: PostgresChartRepository) -> None:
        result = await port.get(CompanyId('test'), 'revenue_trend', overrides={'periods': 2})
        assert isinstance(result, dict)
        assert result['labels']

    @pytest.mark.asyncio
    async def test_get_unknown_chart_returns_empty(self, port: PostgresChartRepository) -> None:
        assert await port.get(CompanyId('test'), 'unknown') == {}


class TestPostgresChartRepositoryAdapter:
    @pytest.mark.asyncio
    async def test_returns_empty_without_kpi_repo(self) -> None:
        deps = ChartAdapterDependencies(
            chart_specs={'revenue_trend': {'chart_id': 'revenue_trend', 'kpi_codes': ['revenue']}}
        )
        port = PostgresChartRepository(config=None, deps=deps)
        assert await port.get(CompanyId('test'), 'revenue_trend') == {}

    @pytest.mark.asyncio
    async def test_points_carry_computation_status(self, port: PostgresChartRepository) -> None:
        result = await port.get(CompanyId('test'), 'revenue_trend')
        for ds in result['datasets']:
            for point in ds.get('points', []):
                assert 'computation_status' in point
