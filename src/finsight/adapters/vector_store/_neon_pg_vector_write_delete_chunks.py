"""Helper for NeonPgVectorWrite.delete_chunks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .neon_pg_vector_write import _TABLE, _in_params, _rowcount, _text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import ChunkId, CompanyId

    from .neon_pg_vector_write import NeonPgVectorWrite


def _forget_memory(self: NeonPgVectorWrite, company: str, keys: list[str]) -> int:
    records = self._memory.get(company)
    if records is None:
        return 0
    deleted = 0
    for key in keys:
        if key in records:
            del records[key]
            deleted += 1
    return deleted


async def _delete_chunks(
    self: NeonPgVectorWrite,
    company_id: CompanyId,
    chunk_ids: Sequence[ChunkId],
    **kwargs: object,
) -> int:
    company = _text(company_id)
    keys = [_text(chunk_id) for chunk_id in chunk_ids]
    if self._session is not None:
        if not keys:
            return 0
        await self._set_rls_context(company)
        placeholders, params = _in_params(keys, 'chunk_id')
        params['company_id'] = company
        result = await self._execute(
            f'DELETE FROM {_TABLE} WHERE company_id = :company_id AND chunk_id IN ({placeholders})',
            params,
        )
        _forget_memory(self, company, keys)
        return _rowcount(result)
    return _forget_memory(self, company, keys)
