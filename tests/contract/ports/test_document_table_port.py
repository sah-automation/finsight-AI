"""Contract tests for DocumentTablePort interface."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from finsight.adapters.repositories.postgres_document_table_repository import (
    PostgresDocumentTableRepository,
)
from finsight.core.types import CompanyId
from finsight.domain.entities.document_table import DocumentTable
from finsight.domain.ports.document_table_port import DocumentTablePort


def _table(table_id: str) -> DocumentTable:
    return DocumentTable(
        company_id=CompanyId('test'),
        document_id='doc-1',
        version_id='v1',
        page=1,
        index=0,
        table_id=table_id,
        payload={
            'table_id': table_id,
            'headers': ['Item', 'Total'],
            'rows': [['Revenue', 100]],
            'row_count': 1,
            'column_count': 2,
            'needs_review': False,
        },
    )


@pytest.fixture
def port() -> PostgresDocumentTableRepository:
    return PostgresDocumentTableRepository()


class TestDocumentTablePortContract:
    def test_implements_port(self, port: PostgresDocumentTableRepository) -> None:
        assert isinstance(port, DocumentTablePort)

    @pytest.mark.asyncio
    async def test_get_returns_table(self, port: PostgresDocumentTableRepository) -> None:
        port.get = AsyncMock(return_value=_table('t1'))  # type: ignore[method-assign]
        result = await port.get(CompanyId('test'), 't1')
        assert result is not None
        assert result.table_id == 't1'

    @pytest.mark.asyncio
    async def test_list_tables_for_citation(self, port: PostgresDocumentTableRepository) -> None:
        port.get = AsyncMock(  # type: ignore[method-assign]
            side_effect=[_table('t1'), None]
        )
        result = await port.list_tables_for_citation(CompanyId('test'), ['t1', 'missing'])
        assert len(result) == 1
        assert result[0].table_id == 't1'

    @pytest.mark.asyncio
    async def test_list_tables_for_citation_empty(self) -> None:
        port = PostgresDocumentTableRepository()
        port.get = AsyncMock(return_value=None)  # type: ignore[method-assign]
        assert await port.list_tables_for_citation(CompanyId('test'), []) == []
