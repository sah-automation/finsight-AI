"""Contract tests for KpiPort interface."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from finsight.adapters.repositories.postgres_kpi_repository import PostgresKpiRepository
from finsight.core.types import CompanyId
from finsight.domain.ports.kpi_port import KpiPort


@pytest.fixture
def port() -> PostgresKpiRepository:
    """Create a PostgresKpiRepository with an in-memory inner repo."""
    return PostgresKpiRepository(config=None)


class TestKpiPortContract:
    """Contract tests that any KpiPort implementation must satisfy."""

    def test_implements_port(self, port: PostgresKpiRepository) -> None:
        assert isinstance(port, KpiPort)

    @pytest.mark.asyncio
    async def test_list_returns_rows(self, port: PostgresKpiRepository) -> None:
        port._inner.get_current = AsyncMock(  # type: ignore[attr-defined]
            return_value=[{'kpi_code': 'revenue', 'value': '1000'}]
        )
        result = await port.list(CompanyId('test'), ['revenue'])
        assert isinstance(result, list)
        assert result[0]['kpi_code'] == 'revenue'

    @pytest.mark.asyncio
    async def test_list_applies_period_filters(self, port: PostgresKpiRepository) -> None:
        port._inner.get_current = AsyncMock(return_value=[])  # type: ignore[attr-defined]
        await port.list(CompanyId('test'), ['revenue'], ['2024-Q1', '2024-Q2'])
        call_args = port._inner.get_current.call_args  # type: ignore[attr-defined]
        filters = call_args.kwargs['filters']
        assert filters['kpi_codes'] == ['revenue']
        assert filters['periods'] == ['2024-Q1', '2024-Q2']

    @pytest.mark.asyncio
    async def test_list_returns_empty_when_no_rows(self, port: PostgresKpiRepository) -> None:
        port._inner.get_current = AsyncMock(return_value=[])  # type: ignore[attr-defined]
        result = await port.list(CompanyId('test'), ['unknown'])
        assert result == []


class TestPostgresKpiRepositoryAdapter:
    """Adapter-specific behaviour."""

    @pytest.mark.asyncio
    async def test_wraps_inner_repository(self) -> None:
        inner = MagicMock()
        inner.get_current = AsyncMock(return_value=[{'kpi_code': 'net_margin'}])
        adapter = PostgresKpiRepository(config=None)
        adapter._inner = inner  # type: ignore[attr-defined]
        result = await adapter.list(CompanyId('test'), ['net_margin'])
        assert result == [{'kpi_code': 'net_margin'}]
        inner.get_current.assert_awaited_once()
