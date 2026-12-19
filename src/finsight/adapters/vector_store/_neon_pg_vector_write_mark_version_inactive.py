"""Helper for NeonPgVectorWrite.mark_version_inactive."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .neon_pg_vector_write import _TABLE, _in_params, _rowcount, _text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId

    from .neon_pg_vector_write import NeonPgVectorWrite


def _mark_memory_inactive(
    self: NeonPgVectorWrite, company: str, version: str, exclude: set[str]
) -> None:
    for record in self._memory.get(company, {}).values():
        if (
            _text(record.get('chunk_id')) not in exclude
            and record.get('version_id') == version
            and record.get('is_active')
        ):
            record['is_active'] = False


async def _mark_version_inactive(
    self: NeonPgVectorWrite,
    company_id: CompanyId,
    version_id: str,
    *,
    exclude_chunk_ids: Sequence[object] = (),
    **kwargs: object,
) -> int:
    company = _text(company_id)
    version = _text(version_id)
    exclude = {_text(c) for c in exclude_chunk_ids}
    if self._session is None:
        if not self._memory.get(company):
            return 0
        before = sum(
            1
            for record in self._memory[company].values()
            if record.get('version_id') == version and record.get('is_active')
        )
        _mark_memory_inactive(self, company, version, exclude)
        after = sum(
            1
            for record in self._memory[company].values()
            if record.get('version_id') == version and record.get('is_active')
        )
        return before - after
    await self._set_rls_context(company)
    sql = (
        f'UPDATE {_TABLE} SET is_active = FALSE, updated_at = now() '
        'WHERE company_id = :company_id AND version_id = :version_id AND is_active = TRUE'
    )
    params: dict[str, object] = {'company_id': company, 'version_id': version}
    if exclude:
        placeholders, list_params = _in_params(sorted(exclude), 'exclude_id')
        sql += f' AND chunk_id NOT IN ({placeholders})'
        params.update(list_params)
    result = await self._execute(sql, params)
    _mark_memory_inactive(self, company, version, exclude)
    return _rowcount(result)
