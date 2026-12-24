"""SQL helpers for PostgresDocumentOrderedBlockRepository."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from finsight.core.types import CompanyId
from finsight.domain.entities.document_ordered_block import DocumentOrderedBlock

if TYPE_CHECKING:
    from collections.abc import Mapping

_COLUMNS = (
    'id, company_id, document_id, version_id, block_order, block_type, text, '
    'heading_level, start_char, end_char, table_id, table_row_start, table_row_end, '
    'page_number, chunk_id, chunk_body_start, chunk_body_end, '
    'first_block_order, last_block_order, section_heading, is_active, created_at'
)

_WINDOW_SQL = (
    f'SELECT {_COLUMNS} FROM document_ordered_blocks '
    'WHERE company_id = :company_id AND version_id = :version_id '
    'AND block_order >= :first_order AND block_order <= :last_order '
    'AND is_active = :is_active '
    'ORDER BY block_order LIMIT :row_limit'
)

_VERSION_SQL = (
    f'SELECT {_COLUMNS} FROM document_ordered_blocks '
    'WHERE company_id = :company_id AND version_id = :version_id '
    'AND is_active = :is_active ORDER BY block_order'
)

_UPSERT_SQL = (
    'INSERT INTO document_ordered_blocks '
    '(' + _COLUMNS + ') VALUES ('
    ':id, :company_id, :document_id, :version_id, :block_order, :block_type, :text, '
    ':heading_level, :start_char, :end_char, :table_id, :table_row_start, :table_row_end, '
    ':page_number, :chunk_id, :chunk_body_start, :chunk_body_end, '
    ':first_block_order, :last_block_order, :section_heading, :is_active, :created_at) '
    'ON CONFLICT (company_id, version_id, block_order) DO UPDATE SET '
    'document_id = EXCLUDED.document_id, block_type = EXCLUDED.block_type, '
    'text = EXCLUDED.text, heading_level = EXCLUDED.heading_level, '
    'start_char = EXCLUDED.start_char, end_char = EXCLUDED.end_char, '
    'table_id = EXCLUDED.table_id, table_row_start = EXCLUDED.table_row_start, '
    'table_row_end = EXCLUDED.table_row_end, page_number = EXCLUDED.page_number, '
    'chunk_id = EXCLUDED.chunk_id, chunk_body_start = EXCLUDED.chunk_body_start, '
    'chunk_body_end = EXCLUDED.chunk_body_end, '
    'first_block_order = EXCLUDED.first_block_order, '
    'last_block_order = EXCLUDED.last_block_order, '
    'section_heading = EXCLUDED.section_heading, is_active = EXCLUDED.is_active'
)

_DELETE_VERSION_SQL = (
    'DELETE FROM document_ordered_blocks '
    'WHERE company_id = :company_id AND version_id = :version_id'
)

_PURGE_VERSIONS_SQL = (
    'DELETE FROM document_ordered_blocks '
    'WHERE company_id = :company_id AND version_id IN ('
    'SELECT id FROM document_versions '
    'WHERE company_id = :company_id '
    'AND created_at < now() - make_interval(days => :days))'
)

_PURGE_DELETED_SQL = (
    'DELETE FROM document_ordered_blocks '
    'WHERE company_id = :company_id AND document_id IN ('
    'SELECT id FROM documents '
    'WHERE company_id = :company_id AND deleted_at IS NOT NULL '
    'AND deleted_at < now() - make_interval(days => :days))'
)


def _company(value: object) -> str:
    return str(CompanyId(str(value)))


def _block_params(company: str, block: DocumentOrderedBlock) -> dict[str, Any]:
    return {
        'id': str(block.id),
        'company_id': company,
        'document_id': str(block.document_id or ''),
        'version_id': str(block.version_id),
        'block_order': int(block.block_order),
        'block_type': block.block_type,
        'text': block.text,
        'heading_level': block.heading_level,
        'start_char': block.start_char,
        'end_char': block.end_char,
        'table_id': block.table_id,
        'table_row_start': block.table_row_start,
        'table_row_end': block.table_row_end,
        'page_number': block.page_number,
        'chunk_id': block.chunk_id,
        'chunk_body_start': block.chunk_body_start,
        'chunk_body_end': block.chunk_body_end,
        'first_block_order': block.first_block_order,
        'last_block_order': block.last_block_order,
        'section_heading': block.section_heading,
        'is_active': bool(block.is_active),
        'created_at': block.created_at or datetime.now(UTC),
    }


def _row_to_block(row: Any) -> DocumentOrderedBlock | None:
    if row is None:
        return None
    values: Mapping[str, Any] = dict(row._mapping) if hasattr(row, '_mapping') else dict(row)
    return DocumentOrderedBlock(
        id=str(values['id']),
        company_id=CompanyId(str(values['company_id'])),
        document_id=str(values.get('document_id') or ''),
        version_id=str(values['version_id']),
        block_order=int(values['block_order']),
        block_type=str(values['block_type']),  # type: ignore[arg-type]
        text=values.get('text'),
        heading_level=values.get('heading_level'),
        start_char=values.get('start_char'),
        end_char=values.get('end_char'),
        table_id=values.get('table_id'),
        table_row_start=values.get('table_row_start'),
        table_row_end=values.get('table_row_end'),
        page_number=values.get('page_number'),
        chunk_id=values.get('chunk_id'),
        chunk_body_start=values.get('chunk_body_start'),
        chunk_body_end=values.get('chunk_body_end'),
        first_block_order=values.get('first_block_order'),
        last_block_order=values.get('last_block_order'),
        section_heading=values.get('section_heading'),
        is_active=bool(values.get('is_active', True)),
        created_at=values.get('created_at') or datetime.now(UTC),
    )


def _rowcount(result: Any, default: int = 0) -> int:
    value = getattr(result, 'rowcount', None)
    return int(value) if isinstance(value, int) and value >= 0 else default


def _memory_window(
    store: Mapping[tuple[str, int], DocumentOrderedBlock],
    version_id: str,
    first_order: int,
    last_order: int,
    limit: int,
) -> list[DocumentOrderedBlock]:
    return sorted(
        (
            block
            for block in store.values()
            if str(block.version_id) == version_id
            and block.is_active
            and first_order <= block.block_order <= last_order
        ),
        key=lambda block: block.block_order,
    )[:limit]


__all__ = [
    '_DELETE_VERSION_SQL',
    '_PURGE_DELETED_SQL',
    '_PURGE_VERSIONS_SQL',
    '_UPSERT_SQL',
    '_VERSION_SQL',
    '_WINDOW_SQL',
    '_block_params',
    '_company',
    '_row_to_block',
    '_rowcount',
]
