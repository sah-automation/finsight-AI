"""Build table blocks from cited document tables (issue #561)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from finsight.domain.entities.answer import AnswerBlock
from finsight.domain.entities.table_block import TableBlock

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId
    from finsight.domain.ports.document_table_port import DocumentTablePort
    from finsight.domain.value_objects.citation import Citation


def _block_for_table(document_table: Any, citations: Sequence[Citation]) -> TableBlock:
    """Convert a normalized document table into a cited TableBlock."""
    table_citations = [c for c in citations if c.table_id == document_table.table_id] or list(
        citations[:1]
    )
    return TableBlock(
        title=document_table.table_id or f'Table {document_table.table_id}',
        headers=document_table.headers,
        rows=[[str(cell) for cell in row] for row in document_table.rows],
        units=None,
        currency=None,
        period=None,
        highlighted_row=None,
        citations=table_citations,
        source_table_id=document_table.table_id,
    )


async def build_cited_table_blocks(
    table_port: DocumentTablePort,
    company_id: CompanyId,
    citations: Sequence[Citation],
) -> list[AnswerBlock]:
    """Fetch tables referenced by citations and wrap each in a block."""
    table_ids = [c.table_id for c in citations if c.table_id]
    if not table_ids:
        return []
    document_tables = await table_port.list_tables_for_citation(company_id, table_ids)
    return [
        _block_for_table(document_table, citations)
        for document_table in document_tables
        if document_table.rows
    ]
