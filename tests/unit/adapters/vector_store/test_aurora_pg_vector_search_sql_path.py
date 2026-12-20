"""SQL-path regression: hybrid keyword search must use ts_rank (#576)."""

from __future__ import annotations

from typing import Any

import pytest

from finsight.adapters.vector_store.aurora_pg_vector_search import AuroraPgVectorSearch
from finsight.core.types import CompanyId


class _Result:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[dict[str, object]]:
        return self._rows


class _CapturingSession:
    def __init__(self) -> None:
        self.statements: list[tuple[str, dict[str, object]]] = []

    def execute(self, statement: object, params: dict[str, object] | None = None) -> Any:
        sql = str(getattr(statement, 'text', statement))
        payload = dict(params or {})
        self.statements.append((sql, payload))
        return _Result([])


def _ranking_statement(
    statements: list[tuple[str, dict[str, object]]],
) -> tuple[str, dict[str, object]]:
    return next(
        (sql, params)
        for sql, params in statements
        if 'ts_rank' in sql.lower() or 'plainto_tsquery' in sql.lower()
    )


@pytest.mark.asyncio
async def test_search_uses_ts_rank_for_question_style_keyword_query() -> None:
    session = _CapturingSession()
    search = AuroraPgVectorSearch(session=session)

    results = await search.search(
        CompanyId('company-a'),
        query='What is the total on invoice INV-2026-0912?',
        embedding=[0.1, 0.2],
        vector_weight=0.7,
        keyword_weight=0.3,
    )

    assert results == []
    ranking_sql, ranking_params = _ranking_statement(session.statements)
    assert 'ts_rank(' in ranking_sql
    assert 'ts_rank_cd(' not in ranking_sql
    assert "plainto_tsquery('english', :query)" in ranking_sql
    assert ranking_params['query'] == 'What is the total on invoice INV-2026-0912?'
