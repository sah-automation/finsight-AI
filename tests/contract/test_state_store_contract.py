"""Contract tests for the durable state-store seam (issue #513).

Each Step Functions task is a separate Lambda invocation, so pipeline state must
survive a process restart. These tests pin the port contract for both
implementations and the S3 adapter's JSON/key behaviour.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest

from finsight.adapters.state_store.in_memory_state_store import InMemoryStateStore
from finsight.adapters.state_store.s3_state_store import S3StateStore
from finsight.composition.state_store import build_state_store
from finsight.core.types import CompanyId
from finsight.domain.entities.document_table import DocumentTable

if TYPE_CHECKING:
    from finsight.domain.ports.state_store import StateStore

pytestmark = pytest.mark.contract


class _FakeS3Client:
    """Minimal in-memory stand-in for the boto3 S3 client."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.put_calls: list[dict[str, Any]] = []

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        bucket, key, body = kwargs['Bucket'], kwargs['Key'], kwargs['Body']
        self.put_calls.append({'Bucket': bucket, 'Key': key, 'Body': body, **kwargs})
        self.objects[(bucket, key)] = body
        return {}

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        return {'Body': _Body(self.objects[(kwargs['Bucket'], kwargs['Key'])])}

    def delete_object(self, **kwargs: Any) -> dict[str, Any]:
        self.objects.pop((kwargs['Bucket'], kwargs['Key']), None)
        return {}


class _Body:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload


class _MissingKeyError(Exception):
    code = 'NoSuchKey'


def _s3_store(client: _FakeS3Client, **kwargs: Any) -> StateStore:
    return S3StateStore(bucket='state-bucket', client=client, **kwargs)


@pytest.mark.parametrize('implementation', ['in_memory', 's3'])
async def test_state_store_round_trips_json_mapping(implementation: str) -> None:
    if implementation == 'in_memory':
        store: StateStore = InMemoryStateStore()
    else:
        store = _s3_store(_FakeS3Client())

    await store.set('version-1', {'reader_result': {'text': 'hello'}, 'count': 2})

    assert await store.get('version-1') == {'reader_result': {'text': 'hello'}, 'count': 2}
    assert await store.load('version-1') == {'reader_result': {'text': 'hello'}, 'count': 2}


@pytest.mark.parametrize('implementation', ['in_memory', 's3'])
async def test_state_store_returns_none_for_missing_key(implementation: str) -> None:
    if implementation == 'in_memory':
        store: StateStore = InMemoryStateStore()
    else:
        store = _s3_store(_FakeS3Client())

    assert await store.get('missing') is None


@pytest.mark.parametrize('implementation', ['in_memory', 's3'])
async def test_state_store_delete_removes_value(implementation: str) -> None:
    if implementation == 'in_memory':
        store: StateStore = InMemoryStateStore()
    else:
        store = _s3_store(_FakeS3Client())

    await store.set('version-1', {'count': 1})
    await store.delete('version-1')

    assert await store.get('version-1') is None


async def test_s3_store_serializes_document_table_objects() -> None:

    client = _FakeS3Client()
    store = _s3_store(client)
    table = DocumentTable(
        company_id=CompanyId('company-a'),
        document_id='doc-1',
        version_id='ver-1',
        table_id='table-1',
        payload={'rows': [['A', 1]]},
    )

    await store.set('version-1', {'tables': [table]})

    key = ('state-bucket', '_pipeline_state/version-1.json')
    stored = json.loads(client.objects[key])
    assert stored['tables'][0]['table_id'] == 'table-1'
    assert stored['tables'][0]['payload'] == {'rows': [['A', 1]]}


async def test_s3_store_writes_json_under_the_documents_prefix() -> None:
    client = _FakeS3Client()
    store = _s3_store(client)

    await store.set('version-1', {'reader_result': {'text': 'hello'}})

    key = ('state-bucket', '_pipeline_state/version-1.json')
    assert key in client.objects
    assert json.loads(client.objects[key]) == {'reader_result': {'text': 'hello'}}
    assert client.objects[key] == client.put_calls[0]['Body']


async def test_s3_store_missing_object_is_none_not_an_error() -> None:
    client = _FakeS3Client()

    def _raise(**_kwargs: Any) -> dict[str, Any]:
        raise _MissingKeyError('The specified key does not exist.')

    client.get_object = _raise  # type: ignore[method-assign]
    store = _s3_store(client)

    assert await store.get('version-1') is None


def test_constructor_requires_a_bucket() -> None:
    with pytest.raises(ValueError, match='bucket'):
        S3StateStore(client=_FakeS3Client())


def test_build_state_store_selects_s3_when_a_bucket_is_configured() -> None:
    class _Storage:
        documents_bucket = 'configured-bucket'

    class _Config:
        storage = _Storage()

    store = build_state_store(config=_Config(), client=_FakeS3Client())

    assert isinstance(store, S3StateStore)
    assert store.bucket == 'configured-bucket'


def test_build_state_store_falls_back_to_in_memory_without_a_bucket() -> None:
    class _Storage:
        documents_bucket = ''

    class _Config:
        storage = _Storage()

    assert isinstance(build_state_store(config=_Config()), InMemoryStateStore)


def test_build_state_store_honours_explicit_store() -> None:
    provided = InMemoryStateStore()

    assert build_state_store(state_store=provided) is provided
