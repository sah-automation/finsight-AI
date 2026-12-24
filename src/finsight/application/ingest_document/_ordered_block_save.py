"""Persist ordered document blocks inside the ingestion save transaction."""

from __future__ import annotations

from typing import Any

from finsight.core.types import CompanyId
from finsight.domain.services.ordered_block_builder import OrderedBlockBuilder
from finsight.domain.value_objects.reader_result import ReaderResult
from finsight.domain.value_objects.word_heading_rule import WordHeadingRule


def build_version_ordered_blocks(
    *,
    company_id: CompanyId,
    version_id: str,
    document_id: str,
    reader_result: Any,
    chunks: list[Any],
    persisted_tables: list[Any],
    config: Any = None,
) -> list[Any]:
    """Build fresh ordered blocks for a version; order is always recomputed."""
    if not isinstance(reader_result, ReaderResult):
        return []
    if not reader_result.text or not chunks:
        return []
    heading_rule = WordHeadingRule.from_config(config) if config is not None else None
    return OrderedBlockBuilder().build(
        reader_result,
        chunks,
        company_id=company_id,
        version_id=version_id,
        document_id=document_id,
        heading_rule=heading_rule,
        persisted_tables=persisted_tables,
    )


async def persist_version_ordered_blocks(
    repository: Any,
    *,
    company_id: CompanyId,
    version_id: str,
    document_id: str,
    reader_result: Any,
    chunks: list[Any],
    persisted_tables: list[Any],
    config: Any = None,
) -> int:
    """Upsert all ordered blocks for one version (replacing any prior order)."""
    if repository is None:
        return 0
    blocks = build_version_ordered_blocks(
        company_id=company_id,
        version_id=version_id,
        document_id=document_id,
        reader_result=reader_result,
        chunks=chunks,
        persisted_tables=persisted_tables,
        config=config,
    )
    if not blocks:
        return 0
    await repository.upsert_version_blocks(company_id, blocks)
    return len(blocks)


__all__ = ['build_version_ordered_blocks', 'persist_version_ordered_blocks']
