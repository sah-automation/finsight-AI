"""Session-backed persistence contract for NeonPgVectorWrite.

The production composition uses ``neon_pgvector`` with a live database session.
Vectors must land in ``document_chunks.embedding``; an in-memory-only write is
not persistence (issue #570).
"""

from __future__ import annotations

from typing import Any

import pytest

from finsight.adapters.vector_store.neon_pg_vector_write import NeonPgVectorWrite
from finsight.core.types import CompanyId, DocumentId
from finsight.domain.entities.chunk import Chunk

pytestmark = pytest.mark.contract

COMPANY = CompanyId('company-a')


class _Result:
    def __init__(self, rows: list[Any] | None = None, rowcount: int = 0) -> None:
        self._rows = rows or []
        self.rowcount = rowcount

    def fetchall(self) -> list[Any]:
        return self._rows


class _Row:
    def __init__(self, **values: Any) -> None:
        self._mapping = values


class _FakeSession:
    def __init__(self, rows: list[Any] | None = None, rowcount: int = 0) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._rows = rows or []
        self._rowcount = rowcount

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        self.calls.append((str(statement), dict(params or {})))
        return _Result(rows=self._rows, rowcount=self._rowcount)


def _chunk(version_id: str = 'version-1') -> Chunk:
    return Chunk.create(
        company_id=COMPANY,
        document_id=DocumentId('document-a'),
        version_id=version_id,
        text='Revenue was 100.',
        embedding_model_version='embedding-v1',
    )


async def test_upsert_writes_embedding_to_document_chunks() -> None:
    session = _FakeSession()
    writer = NeonPgVectorWrite(session=session)
    chunk = _chunk()

    written = await writer.upsert_chunks(
        COMPANY, 'version-1', chunks=[chunk], vectors=[[0.25, 0.5, 0.75, 1.0]]
    )

    assert written == 1
    inserts = [call for call in session.calls if 'INSERT INTO document_chunks' in call[0]]
    assert len(inserts) == 1
    sql, params = inserts[0]
    assert 'CAST(:embedding AS vector)' in sql
    assert params['company_id'] == str(COMPANY)
    assert params['chunk_id'] == str(chunk.chunk_id)
    assert params['version_id'] == 'version-1'
    assert params['embedding'] == '[0.25, 0.5, 0.75, 1.0]'


async def test_existing_state_is_read_from_the_database() -> None:
    chunk = _chunk()
    row = _Row(
        chunk_id=str(chunk.chunk_id),
        version_id='version-1',
        content_hash=chunk.content_hash,
        embedding_model_version='embedding-v1',
        has_embedding=True,
        is_active=False,
    )
    session = _FakeSession(rows=[row])
    writer = NeonPgVectorWrite(session=session)

    written = await writer.upsert_chunks(
        COMPANY, 'version-1', chunks=[chunk], vectors=[[0.25, 0.5, 0.75, 1.0]]
    )

    assert written == 0
    assert any('SELECT' in sql and 'has_embedding' in sql for sql, _ in session.calls)
    assert not any('INSERT INTO document_chunks' in sql for sql, _ in session.calls)


async def test_commit_version_activates_persisted_vectors() -> None:
    session = _FakeSession(rowcount=1)
    writer = NeonPgVectorWrite(session=session)

    activated = await writer.commit_version(COMPANY, 'version-1')

    assert activated == 1
    assert any(
        'UPDATE document_chunks' in sql and 'embedding IS NOT NULL' in sql
        for sql, _ in session.calls
    )
