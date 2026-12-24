"""Contract tests for the DocumentOrderedBlockRepository port and adapter."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from finsight.adapters.repositories._postgres_document_ordered_block_repository__window import (
    _WINDOW_SQL,
)
from finsight.adapters.repositories.postgres_document_ordered_block_repository import (
    PostgresDocumentOrderedBlockRepository,
)
from finsight.core.types import CompanyId
from finsight.domain.entities.document_ordered_block import DocumentOrderedBlock

if TYPE_CHECKING:
    from finsight.domain.ports.document_ordered_block_repository import (
        DocumentOrderedBlockRepository,
    )

pytestmark = pytest.mark.contract

COMPANY = CompanyId('company-a')
OTHER_COMPANY = CompanyId('company-b')


def _block(
    block_order: int,
    *,
    block_type: str = 'paragraph',
    text: str = '',
    start_char: int = 0,
    end_char: int = 0,
    table_id: str | None = None,
    table_row_start: int | None = None,
    table_row_end: int | None = None,
    page_number: int | None = 1,
    chunk_id: str | None = None,
    chunk_body_start: int | None = None,
    chunk_body_end: int | None = None,
    first_block_order: int | None = None,
    last_block_order: int | None = None,
    created_at: datetime | None = None,
    version_id: str = 'version-1',
    company_id: CompanyId = COMPANY,
    document_id: str = 'document-a',
) -> DocumentOrderedBlock:
    return DocumentOrderedBlock(
        id=str(uuid.uuid4()),
        company_id=company_id,
        document_id=document_id,
        version_id=version_id,
        block_order=block_order,
        block_type=block_type,
        text=text,
        heading_level=None,
        start_char=start_char,
        end_char=end_char,
        table_id=table_id,
        table_row_start=table_row_start,
        table_row_end=table_row_end,
        page_number=page_number,
        chunk_id=chunk_id,
        chunk_body_start=chunk_body_start,
        chunk_body_end=chunk_body_end,
        first_block_order=first_block_order,
        last_block_order=last_block_order,
        section_heading=None,
        is_active=True,
        created_at=created_at or datetime.now(UTC),
    )


@pytest.fixture
def repository() -> DocumentOrderedBlockRepository:
    return PostgresDocumentOrderedBlockRepository()


class TestDocumentOrderedBlockRepositoryContract:
    def test_window_sql_uses_company_version_order_bounds_and_limit(self) -> None:
        assert 'company_id = :company_id' in _WINDOW_SQL
        assert 'version_id = :version_id' in _WINDOW_SQL
        assert 'block_order >= :first_order' in _WINDOW_SQL
        assert 'block_order <= :last_order' in _WINDOW_SQL
        assert 'ORDER BY block_order' in _WINDOW_SQL
        assert 'LIMIT :row_limit' in _WINDOW_SQL

    async def test_upsert_replaces_all_blocks_for_version(
        self, repository: DocumentOrderedBlockRepository
    ) -> None:
        await repository.upsert_version_blocks(
            COMPANY, [_block(0, text='First'), _block(1, text='Second')]
        )
        await repository.upsert_version_blocks(COMPANY, [_block(0, text='Replaced')])

        stored = await repository.list_version_blocks(COMPANY, 'version-1')
        assert len(stored) == 1
        assert stored[0].block_order == 0
        assert stored[0].text == 'Replaced'

    async def test_window_reads_only_the_requested_block_range(
        self, repository: DocumentOrderedBlockRepository
    ) -> None:
        blocks = [_block(order, text=f'line-{order}') for order in range(50)]
        await repository.upsert_version_blocks(COMPANY, blocks)

        window = await repository.list_window(COMPANY, 'version-1', 10, 14)
        assert [block.block_order for block in window] == [10, 11, 12, 13, 14]
        assert [block.text for block in window] == [f'line-{order}' for order in range(10, 15)]

    async def test_chunk_to_block_mapping_is_persisted(
        self, repository: DocumentOrderedBlockRepository
    ) -> None:
        await repository.upsert_version_blocks(
            COMPANY,
            [
                _block(
                    0,
                    text='Pricing terms',
                    start_char=0,
                    end_char=13,
                    chunk_id='chunk-1',
                    chunk_body_start=0,
                    chunk_body_end=13,
                    first_block_order=0,
                    last_block_order=2,
                ),
                _block(
                    1,
                    block_type='table',
                    table_id='table-1',
                    table_row_start=0,
                    table_row_end=2,
                    chunk_id='chunk-1',
                    first_block_order=0,
                    last_block_order=2,
                ),
            ],
        )

        stored = await repository.list_version_blocks(COMPANY, 'version-1')
        assert stored[0].chunk_body_start == 0
        assert stored[0].chunk_body_end == 13
        assert stored[0].first_block_order == 0
        assert stored[0].last_block_order == 2
        assert stored[1].table_id == 'table-1'
        assert stored[1].table_row_start == 0
        assert stored[1].table_row_end == 2

    async def test_cross_company_isolation(
        self, repository: DocumentOrderedBlockRepository
    ) -> None:
        await repository.upsert_version_blocks(COMPANY, [_block(0, text='Company A')])

        assert await repository.list_version_blocks(OTHER_COMPANY, 'version-1') == []
        assert await repository.list_window(OTHER_COMPANY, 'version-1', 0, 10) == []

    async def test_purge_expired_versions_leaves_recent_versions_untouched(
        self, repository: DocumentOrderedBlockRepository
    ) -> None:
        old = datetime.now(UTC) - timedelta(days=400)
        await repository.upsert_version_blocks(
            COMPANY,
            [_block(0, version_id='old-version', created_at=old)],
        )
        await repository.upsert_version_blocks(COMPANY, [_block(0, version_id='version-1')])

        deleted = await repository.purge_expired_versions(COMPANY, 365)
        assert deleted == 1
        assert await repository.list_version_blocks(COMPANY, 'old-version') == []
        assert len(await repository.list_version_blocks(COMPANY, 'version-1')) == 1

    async def test_purge_expired_deleted_documents_only_removes_listed_documents(
        self, repository: DocumentOrderedBlockRepository
    ) -> None:
        await repository.upsert_version_blocks(
            COMPANY,
            [
                _block(0, version_id='version-1'),
                _block(0, version_id='version-2'),
                _block(0, version_id='version-3', document_id='document-b'),
            ],
        )

        deleted = await repository.purge_expired_deleted_documents(
            COMPANY, 30, document_ids=['document-a']
        )
        assert deleted == 2
        assert await repository.list_version_blocks(COMPANY, 'version-1') == []
        assert len(await repository.list_version_blocks(COMPANY, 'version-3')) == 1
