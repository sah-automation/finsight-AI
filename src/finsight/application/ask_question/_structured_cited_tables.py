"""Build table blocks from cited document tables (issue #561)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from finsight.domain.entities.answer import AnswerBlock
from finsight.domain.entities.table_block import TableBlock
from finsight.domain.services.document_table_headers import resolve_headers

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId
    from finsight.domain.ports.document_table_port import DocumentTablePort
    from finsight.domain.value_objects.citation import Citation


def _payload_value(payload: Any, *names: str) -> Any:
    if not isinstance(payload, Mapping):
        return None
    for name in names:
        value = payload.get(name)
        if value is not None:
            return value
    return None


def _block_for_table(document_table: Any, citations: Sequence[Citation]) -> TableBlock | None:
    """Convert a normalized document table into a cited TableBlock.

    Most tables are already normalised by ingestion. Defensive handling here
    covers rows persisted before the header-normalisation fix: when ``headers``
    is empty and the first row holds column labels, promote it to headers
    rather than dropping or mislabelling the data.
    """
    headers = list(document_table.headers or [])
    rows = [
        [str(cell) for cell in row] if isinstance(row, (list, tuple)) else [str(row)]
        for row in (document_table.rows or [])
    ]
    headers, rows = resolve_headers(headers, rows)
    if not rows:
        return None

    table_citations = [c for c in citations if c.table_id == document_table.table_id] or list(
        citations[:1]
    )
    payload = getattr(document_table, 'payload', None)
    return TableBlock(
        title=document_table.table_id or f'Table {document_table.table_id}',
        headers=[str(cell) for cell in headers],
        rows=[[str(cell) for cell in row] for row in rows],
        units=_payload_value(payload, 'units', 'unit'),
        currency=_payload_value(payload, 'currency', 'currency_code'),
        period=_payload_value(payload, 'period', 'period_label'),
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
    blocks: list[AnswerBlock] = []
    for document_table in document_tables:
        block = _block_for_table(document_table, citations)
        if block is not None:
            blocks.append(block)
    return blocks
