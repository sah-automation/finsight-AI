"""Aurora/Postgres repository for ordered document blocks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from finsight.adapters.base import BaseRepository
from finsight.core.types import CompanyId
from finsight.domain.ports.document_ordered_block_repository import (
    DocumentOrderedBlockRepository as DocumentOrderedBlockRepositoryPort,
)

from ._postgres_document_ordered_block_repository__window import (
    _DELETE_VERSION_SQL,
    _PURGE_DELETED_SQL,
    _PURGE_VERSIONS_SQL,
    _UPSERT_SQL,
    _VERSION_SQL,
    _WINDOW_SQL,
    _block_params,
    _company,
    _memory_window,
    _row_to_block,
    _rowcount,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from finsight.domain.entities.document_ordered_block import DocumentOrderedBlock

_DEFAULT_MAX_WINDOW_ROWS = 500


class PostgresDocumentOrderedBlockRepository(DocumentOrderedBlockRepositoryPort, BaseRepository):
    """Tenant-partitioned ordered block storage with in-memory support for tests."""

    def __init__(self, session: Any | None = None, **kwargs: Any) -> None:
        BaseRepository.__init__(self, session, **kwargs)
        self._memory: dict[str, dict[tuple[str, int], DocumentOrderedBlock]] = {}

    def _version_store(
        self, company: str, version_id: str
    ) -> dict[tuple[str, int], DocumentOrderedBlock]:
        return self._memory.setdefault(company, {})

    @staticmethod
    def _normalise(company: str, block: DocumentOrderedBlock) -> DocumentOrderedBlock:
        if CompanyId(str(block.company_id)) != CompanyId(company):
            raise ValueError('ordered block company_id must match the repository tenant')
        return block

    async def upsert_version_blocks(
        self,
        company_id: CompanyId,
        blocks: Iterable[DocumentOrderedBlock],
    ) -> int:
        company = _company(company_id)
        normalized = [self._normalise(company, block) for block in blocks]
        version_ids = sorted({str(block.version_id) for block in normalized})
        if self._session is None:
            store = self._version_store(company, '')
            for key in [key for key in store if key[0] in set(version_ids)]:
                store.pop(key, None)
            for block in normalized:
                store[(str(block.version_id), int(block.block_order))] = block
            return len(normalized)
        await self._set_rls_context(company)
        for version_id in version_ids:
            await self._execute(
                _DELETE_VERSION_SQL,
                {'company_id': company, 'version_id': version_id},
            )
        for block in normalized:
            await self._execute(_UPSERT_SQL, _block_params(company, block))
        return len(normalized)

    async def list_version_blocks(
        self,
        company_id: CompanyId,
        version_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[DocumentOrderedBlock]:
        company = _company(company_id)
        if self._session is None:
            store = self._version_store(company, str(version_id))
            return sorted(
                (
                    block
                    for block in store.values()
                    if str(block.version_id) == str(version_id)
                    and (include_inactive or block.is_active)
                ),
                key=lambda block: block.block_order,
            )
        await self._set_rls_context(company)
        result = await self._execute(
            _VERSION_SQL,
            {
                'company_id': company,
                'version_id': str(version_id),
                'is_active': bool(include_inactive),
            },
        )
        rows = await self._fetchall(result)
        return [block for row in rows if (block := _row_to_block(row)) is not None]

    async def list_window(
        self,
        company_id: CompanyId,
        version_id: str,
        first_order: int,
        last_order: int,
        *,
        row_limit: int | None = None,
    ) -> list[DocumentOrderedBlock]:
        if last_order < first_order:
            return []
        limit = min(
            max(1, last_order - first_order + 1),
            _DEFAULT_MAX_WINDOW_ROWS if row_limit is None else max(1, int(row_limit)),
        )
        company = _company(company_id)
        if self._session is None:
            return _memory_window(
                self._version_store(company, str(version_id)),
                str(version_id),
                first_order,
                last_order,
                limit,
            )
        return await self._sql_window(company, str(version_id), first_order, last_order, limit)

    async def _sql_window(
        self,
        company: str,
        version_id: str,
        first_order: int,
        last_order: int,
        limit: int,
    ) -> list[DocumentOrderedBlock]:
        await self._set_rls_context(company)
        result = await self._execute(
            _WINDOW_SQL,
            {
                'company_id': company,
                'version_id': version_id,
                'first_order': int(first_order),
                'last_order': int(last_order),
                'is_active': True,
                'row_limit': limit,
            },
        )
        rows = await self._fetchall(result)
        return [block for row in rows if (block := _row_to_block(row)) is not None]

    async def count_version_blocks(self, company_id: CompanyId, version_id: str) -> int:
        return len(await self.list_version_blocks(company_id, version_id))

    async def purge_version_blocks(self, company_id: CompanyId, version_id: str) -> int:
        company = _company(company_id)
        if self._session is None:
            store = self._version_store(company, str(version_id))
            keys = [key for key in store if key[0] == str(version_id)]
            for key in keys:
                store.pop(key, None)
            return len(keys)
        await self._set_rls_context(company)
        result = await self._execute(
            _DELETE_VERSION_SQL,
            {'company_id': company, 'version_id': str(version_id)},
        )
        return _rowcount(result)

    async def purge_expired_versions(self, company_id: CompanyId, retention_days: int) -> int:
        company = _company(company_id)
        if self._session is None:
            cutoff = datetime.now(UTC) - timedelta(days=int(retention_days))
            store = self._version_store(company, '')
            doomed = [
                key
                for key, block in store.items()
                if block.created_at is not None and block.created_at < cutoff
            ]
            for key in doomed:
                store.pop(key, None)
            return len(doomed)
        await self._set_rls_context(company)
        result = await self._execute(
            _PURGE_VERSIONS_SQL,
            {'company_id': company, 'days': int(retention_days)},
        )
        return _rowcount(result)

    async def purge_expired_deleted_documents(
        self,
        company_id: CompanyId,
        retention_days: int,
        *,
        document_ids: Iterable[str] = (),
    ) -> int:
        company = _company(company_id)
        ids = [str(document_id) for document_id in document_ids]
        if self._session is None:
            store = self._version_store(company, '')
            doomed = [key for key, block in store.items() if str(block.document_id) in set(ids)]
            for key in doomed:
                store.pop(key, None)
            return len(doomed)
        await self._set_rls_context(company)
        sql = _PURGE_DELETED_SQL
        params: dict[str, Any] = {'company_id': company, 'days': int(retention_days)}
        if ids:
            sql += ' AND document_id IN (:document_ids)'
            params['document_ids'] = ids
        result = await self._execute(sql, params)
        return _rowcount(result)


__all__ = ['PostgresDocumentOrderedBlockRepository']
