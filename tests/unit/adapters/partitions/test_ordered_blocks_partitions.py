"""Ordered blocks must be in every partition allow-list and indexed for window reads."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from finsight.adapters.partitions._partition_manager_create_partition import (
    _partition_index_statements,
)
from finsight.adapters.partitions._partition_manager_shared import DEFAULT_PARTITION_TABLES
from finsight.application.onboarding.create_company import CreateCompany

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
