"""Durable artifact handoff across Lambda invocations (issue #513, step 3).

The state machine runs each step in its own Lambda, so a step's artifacts must
survive a process restart. These tests drive separate worker instances through a
shared durable store and assert the extracted content is reloaded intact.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from finsight.adapters.state_store.s3_state_store import S3StateStore
from finsight.application.ingest_document.pipeline_step_worker import PipelineStepWorker
from finsight.domain.entities.chunk import Chunk
from finsight.domain.value_objects.reader_result import ReaderResult

pytestmark = pytest.mark.unit

DOC_TEXT = 'revenue was 100 in 2024 and 200 in 2025'
KEY = 'acme/documents/d1/versions/v1/report.pdf'
REQUEST = {
    'company_id': 'acme',
    'document_id': 'd1',
    'version_id': 'v1',
    'key': KEY,
}


class _FakeReader:
    def __init__(self, text: str = DOC_TEXT) -> None:
        self._result = ReaderResult(
            text=text,
            tables=[{'rows': [['Revenue', '100']]}],
            page_numbers=[1],
            confidence=None,
        )

    async def read(self, company_id: Any, source: Any, **kwargs: Any) -> ReaderResult:
        return self._result


class _FakeEmbedding:
    dimensions = 3
    model_id = 'fake-embed'

    async def embed(self, company_id: Any, texts: Any, **kwargs: Any) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


class _FailingEmbedding:
    dimensions = 3
    model_id = 'broken-embed'

    async def embed(self, company_id: Any, texts: Any, **kwargs: Any) -> list[list[float]]:
        raise RuntimeError('gateway POST failed: HTTP 403')


class _TablelessReader(_FakeReader):
    """Reader without tables so the save step needs no document-table repo."""

    def __init__(self, text: str = DOC_TEXT) -> None:
        self._result = ReaderResult(text=text, tables=[], page_numbers=[1], confidence=None)


class _ChunkRepository:
    def __init__(self) -> None:
        self.saved: list[Any] = []

    async def upsert_chunks(self, company_id: Any, chunks: Any) -> None:
        self.saved.extend(chunks)

    async def list_chunks_by_version(self, *args: Any, **kwargs: Any) -> list[Any]:
        return []


class _Body:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        self.objects[(kwargs['Bucket'], kwargs['Key'])] = kwargs['Body']
        return {}

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        return {'Body': _Body(self.objects[(kwargs['Bucket'], kwargs['Key'])])}

    def delete_object(self, **kwargs: Any) -> dict[str, Any]:
        self.objects.pop((kwargs['Bucket'], kwargs['Key']), None)
        return {}


def _store(client: _FakeS3Client) -> Any:
    return S3StateStore(bucket='state-bucket', client=client)


def _worker(step_name: str, store: Any, **kwargs: Any) -> PipelineStepWorker:
    return PipelineStepWorker(
        step_name=step_name,
        reader=kwargs.pop('reader', _FakeReader()),
        embedding=kwargs.pop('embedding', _FakeEmbedding()),
        state_store=store,
        config=None,
        delta_tracking=True,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_read_then_chunk_then_embed_across_lambdas_keeps_content() -> None:
    client = _FakeS3Client()
    store = _store(client)

    read_result = await _worker('read', store).handle(dict(REQUEST))
    chunk_result = await _worker('chunk', store).handle({'step': 'Chunk', 'state': read_result})
    embed_result = await _worker('embed', store).handle({'step': 'Embed', 'state': chunk_result})

    assert read_result['text_length'] == len(DOC_TEXT)
    assert chunk_result['chunk_count'] >= 1
    assert embed_result['embedded_count'] == chunk_result['chunk_count']
    # The handoff itself stays content free.
    assert DOC_TEXT not in json.dumps(embed_result)

    stored = json.loads(client.objects[('state-bucket', '_pipeline_state/v1.json')])
    assert stored['reader_result']['text'] == DOC_TEXT
    chunk_texts = [chunk['text'] for chunk in stored['chunk_entities']]
    assert chunk_texts and all('revenue was 100' in text for text in chunk_texts)
    assert len(stored['vectors']) == chunk_result['chunk_count']


@pytest.mark.asyncio
async def test_embed_step_fails_when_embedding_provider_fails() -> None:
    """A failed gateway call must reach Step Functions, not become zero vectors."""
    client = _FakeS3Client()
    store = _store(client)
    chunk_result = await _worker('chunk', store).handle(dict(REQUEST))

    with pytest.raises(RuntimeError, match='gateway POST failed: HTTP 403'):
        await _worker('embed', store, embedding=_FailingEmbedding()).handle(
            {'step': 'Embed', 'state': chunk_result}
        )

    stored = json.loads(client.objects[('state-bucket', '_pipeline_state/v1.json')])
    assert not any(vector == [0.0, 0.0, 0.0] for vector in stored.get('vectors', []))


@pytest.mark.asyncio
async def test_save_commits_reloaded_chunk_entities_across_lambdas() -> None:
    client = _FakeS3Client()
    store = _store(client)
    chunk_repository = _ChunkRepository()

    read_result = await _worker('read', store, reader=_TablelessReader()).handle(dict(REQUEST))
    chunk_result = await _worker('chunk', store, reader=_TablelessReader()).handle(
        {'step': 'Chunk', 'state': read_result}
    )
    embed_result = await _worker('embed', store).handle({'step': 'Embed', 'state': chunk_result})
    save_result = await _worker('save', store, chunk_repository=chunk_repository).handle(
        {'step': 'Save', 'state': embed_result}
    )
    cascade_result = await _worker('cascade', store).handle(
        {'step': 'Cascade', 'state': save_result}
    )

    assert save_result['status'] == 'committed'
    assert save_result['chunk_count'] == chunk_result['chunk_count']
    assert save_result['vector_count'] == embed_result['embedded_count']
    assert cascade_result['status'] == 'cascaded'
    assert cascade_result['cache_cleared'] is True
    # Save received rebuilt Chunk entities, not JSON dictionaries.
    assert chunk_repository.saved
    assert all(isinstance(chunk, Chunk) for chunk in chunk_repository.saved)
    assert chunk_repository.saved[0].text == DOC_TEXT
    assert DOC_TEXT not in json.dumps(save_result)
    assert DOC_TEXT not in json.dumps(cascade_result)


class _BrokenStateStore:
    """Durable store whose every operation fails."""

    def __init__(self) -> None:
        self.error = RuntimeError('state store unavailable')

    async def get(self, key: Any) -> Any:
        raise self.error

    async def set(self, key: Any, value: Any) -> Any:
        raise self.error

    async def delete(self, key: Any) -> None:
        raise self.error


@pytest.mark.asyncio
async def test_read_step_fails_loudly_when_the_artifact_write_fails() -> None:
    """A lost durable write must fail the step, not hand an empty payload on."""
    worker = _worker('read', _BrokenStateStore(), reader=_TablelessReader())

    with pytest.raises(RuntimeError, match='state store unavailable'):
        await worker.handle(dict(REQUEST))


@pytest.mark.asyncio
async def test_chunk_step_fails_loudly_when_the_artifact_read_fails() -> None:
    worker = _worker('chunk', _BrokenStateStore(), reader=_TablelessReader())

    with pytest.raises(RuntimeError, match='state store unavailable'):
        await worker.handle({'step': 'Chunk', 'state': dict(REQUEST)})
