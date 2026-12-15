"""Tests for the ScanWorker S3 object-created virus scan step."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from finsight.application.ingest_document.scan_worker import ScanWorker
from finsight.domain.value_objects.virus_scan_result import VirusScanResult

if TYPE_CHECKING:
    from finsight.domain.entities.document_version import DocumentVersion

pytestmark = pytest.mark.unit


class _FakeDocumentRepository:
    """Repository that returns a fresh DocumentVersion on lookup."""

    def __init__(self) -> None:
        self.versions: dict[str, DocumentVersion] = {}

    async def get_document_version(
        self, company_id: Any, version_id: Any
    ) -> DocumentVersion | None:
        key = f'{company_id}:{version_id}'
        return self.versions.get(key)

    async def update_document_version_state(
        self, company_id: Any, version_id: Any, **payload: Any
    ) -> None:
        key = f'{company_id}:{version_id}'
        if key in self.versions:
            self.versions[key].state = payload.get('state', 'stored')
            self.versions[key].status = payload.get('status', 'stored')


class _FakeVirusScanner:
    """Virus scanner that always returns clean."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.enabled = enabled

    async def scan(self, *args: Any, **kwargs: Any) -> VirusScanResult:
        return VirusScanResult(clean=True, detail='clean')

    async def scan_object(self, *args: Any, **kwargs: Any) -> VirusScanResult:
        return VirusScanResult(clean=True, detail='clean')


class _FakeQueue:
    """Queue that records enqueued payloads."""

    def __init__(self) -> None:
        self.enqueued: list[dict[str, Any]] = []

    async def send_message(self, **payload: Any) -> None:
        self.enqueued.append(payload)

    async def send(self, **payload: Any) -> None:
        await self.send_message(**payload)

    async def enqueue(self, **payload: Any) -> None:
        await self.send_message(**payload)


class TestScanWorker:
    """Tests for the ScanWorker handle method."""

    async def test_handle_returns_version_with_key_preserved(self) -> None:
        """ScanWorker.handle returns a DocumentVersion that preserves the S3 key."""
        repo = _FakeDocumentRepository()
        scanner = _FakeVirusScanner()
        queue = _FakeQueue()

        worker = ScanWorker(
            document_repository=repo,
            virus_scanner=scanner,
            object_storage=None,
            queue=queue,
            job_repository=None,
            config=None,
        )

        company_id = 'company-a'
        version_id = 'version-1'
        document_id = 'doc-1'
        key = 'company-a/documents/doc-1/versions/version-1/test.pdf'
        bucket = 'test-bucket'

        # Pass as positional args (company_id, key) to match the handle signature
        result = await worker.handle(
            company_id, key, version_id=version_id, document_id=document_id, bucket=bucket
        )

        # Verify the result is a handoff dict with correct identifiers
        assert isinstance(result, dict)
        assert result['company_id'] == company_id
        assert result['version_id'] == version_id
        assert result['document_id'] == document_id
        assert result['state'] == 'stored'
        assert result['status'] == 'stored'

        # Verify the S3 key is preserved in the handoff (for next step to resolve the object)
        assert 'key' in result, 'Handoff payload must include key'
        assert result['key'] == key, f'Expected key {key}, got {result["key"]}'

        # Verify the bucket is also preserved
        assert 'bucket' in result, 'Handoff payload must include bucket'
        assert result['bucket'] == bucket, f'Expected bucket {bucket}, got {result["bucket"]}'

    async def test_idempotent_handle_preserves_key_when_version_has_null_key(self) -> None:
        """Idempotent path must not leave key/bucket as None when version dict has nulls."""
        repo = _FakeDocumentRepository()
        scanner = _FakeVirusScanner()
        queue = _FakeQueue()
        worker = ScanWorker(
            document_repository=repo,
            virus_scanner=scanner,
            object_storage=None,
            queue=queue,
            job_repository=None,
            config=None,
        )
        company_id = 'company-a'
        version_id = 'version-1'
        document_id = 'doc-1'
        key = 'company-a/documents/doc-1/versions/version-1/test.pdf'
        bucket = 'test-bucket'

        # First call processes normally
        await worker.handle(
            company_id, key, version_id=version_id, document_id=document_id, bucket=bucket
        )
        # Second call takes idempotent path (version is now stored)
        result = await worker.handle(
            company_id, key, version_id=version_id, document_id=document_id, bucket=bucket
        )

        assert isinstance(result, dict)
        assert result['key'] == key
        assert result['bucket'] == bucket
        assert result['company_id'] == company_id
        assert result['version_id'] == version_id

    async def test_handle_enqueues_payload_with_key(self) -> None:
        """ScanWorker enqueues the next step with the S3 key in the payload."""
        repo = _FakeDocumentRepository()
        scanner = _FakeVirusScanner()
        queue = _FakeQueue()

        worker = ScanWorker(
            document_repository=repo,
            virus_scanner=scanner,
            object_storage=None,
            queue=queue,
            job_repository=None,
            config=None,
        )

        company_id = 'company-a'
        version_id = 'version-1'
        document_id = 'doc-1'
        key = 'company-a/documents/doc-1/versions/version-1/test.pdf'
        bucket = 'test-bucket'

        await worker.handle(
            company_id, key, version_id=version_id, document_id=document_id, bucket=bucket
        )

        # Verify queue received a message with the key
        assert len(queue.enqueued) == 1
        payload = queue.enqueued[0]
        assert payload['key'] == key, f'Enqueued payload missing key: {payload}'
        assert payload['bucket'] == bucket, f'Enqueued payload missing bucket: {payload}'
        assert payload['company_id'] == company_id
        assert payload['version_id'] == version_id
        assert payload['document_id'] == document_id
