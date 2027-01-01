"""Ordered blocks must be in every partition allow-list and indexed for window reads."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

import pytest

from finsight.adapters.partitions._partition_manager_create_partition import (
    _partition_index_statements,
)
from finsight.adapters.partitions._partition_manager_shared import DEFAULT_PARTITION_TABLES
from finsight.adapters.partitions.partition_manager import PartitionManager
from finsight.adapters.repositories.postgres_document_ordered_block_repository import (
    PostgresDocumentOrderedBlockRepository,
)
from finsight.application.onboarding.create_company import CreateCompany
from finsight.core.types import CompanyId
from finsight.domain.entities.document_ordered_block import DocumentOrderedBlock

_ORDERED_TABLE = 'document_ordered_blocks'
_MIGRATION = (
    Path(__file__).resolve().parents[4]
    / 'migrations'
    / 'versions'
    / '0016_document_ordered_blocks.py'
)


def test_ordered_blocks_in_partition_allow_lists() -> None:
    assert _ORDERED_TABLE in DEFAULT_PARTITION_TABLES
    company_flow = object.__new__(CreateCompany)
    company_flow._partition_manager = None
    assert _ORDERED_TABLE in company_flow._resolve_tables()


def test_partition_indexes_include_company_version_order() -> None:
    statements = _partition_index_statements('p1', _ORDERED_TABLE)
    assert any(
        'company_version_order' in sql and '(company_id, version_id, block_order)' in sql
        for sql in statements
    )


def test_migration_creates_partitioned_table_with_rls_and_grants() -> None:
    spec = importlib.util.spec_from_file_location('migration_0016', _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    executed: list[str] = []

    class _Op:
        @staticmethod
        def execute(sql: str) -> None:
            executed.append(sql)

    module.op = _Op
    module.upgrade()

    combined = '\n'.join(executed)
    assert 'PARTITION BY LIST (company_id)' in combined
    assert 'ENABLE ROW LEVEL SECURITY' in combined
    assert "current_setting('app.company_id', true)::uuid" in combined
    assert 'company_id, version_id, block_order' in combined
    assert 'GRANT SELECT, INSERT, UPDATE, DELETE' in combined
    assert 'PARTITION OF document_ordered_blocks' in combined

    # Downgrade, upgrade and upgrade again over every existing partition.
    executed.clear()
    module.downgrade()
    assert 'DROP TABLE IF EXISTS document_ordered_blocks CASCADE' in '\n'.join(executed)
    executed.clear()
    module.upgrade()
    module.upgrade()
    repeated = '\n'.join(executed)
    assert repeated.count('CREATE TABLE IF NOT EXISTS document_ordered_blocks') == 2
    assert 'FOR VALUES IN' in repeated
    assert 'GRANT SELECT, INSERT, UPDATE, DELETE ON' in repeated


def test_missing_ordered_blocks_partition_blocks_upload_via_partition_manager() -> None:
    manager = PartitionManager(session_or_engine=None)
    assert _ORDERED_TABLE in manager._tables

    executed: list[str] = []

    async def _execute(_self: Any, sql: str, params: dict[str, Any] | None = None) -> None:
        executed.append(sql)

    manager._execute = _execute.__get__(manager)  # type: ignore[method-assign]
    manager._fetch_one = (  # type: ignore[method-assign]
        lambda _sql, _params=None: asyncio.sleep(0, result=None)
    )

    partition = asyncio.run(manager.create_partition(CompanyId('company-a'), _ORDERED_TABLE))

    assert partition.startswith(f'{_ORDERED_TABLE}_company_')
    assert any('PARTITION OF document_ordered_blocks' in sql for sql in executed)
    assert any('company_version_order' in sql for sql in executed)
    assert any('company_version_chunk' in sql for sql in executed)

    # The ordered-blocks table is provisioned with the company, so a missing
    # partition is an infrastructure fault: the write fails loudly instead of
    # silently committing a version with no ordered blocks.
    class _BrokenSession:
        async def execute(self, *_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError('relation for partition does not exist')

        async def commit(self) -> None:
            return None

    repository = PostgresDocumentOrderedBlockRepository(session=_BrokenSession())
    block = DocumentOrderedBlock(
        company_id=CompanyId('company-a'),
        document_id='document-a',
        version_id='version-1',
        block_order=0,
        block_type='paragraph',
        text='Terms apply.',
        start_char=0,
        end_char=12,
    )
    with pytest.raises(RuntimeError, match='partition does not exist'):
        asyncio.run(repository.upsert_version_blocks(CompanyId('company-a'), [block]))
