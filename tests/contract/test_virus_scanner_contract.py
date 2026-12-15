"""Contract tests for the VirusScanner port."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from finsight.adapters.security.virus_scanner import VirusScanner
from finsight.core.types import CompanyId

if TYPE_CHECKING:
    from finsight.domain.ports.virus_scanner import VirusScanner as VirusScannerPort

pytestmark = pytest.mark.contract

COMPANY = CompanyId('company-a')


class _FakeObjectStorage:
    """Fake object storage for virus scanner contract tests."""

    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {
            'company-a/documents/doc1/versions/v1/test.pdf': b'clean pdf content',
            'company-a/scan': b'clean default',
        }
        self.fetched: list[str] = []

    async def get_object(self, company_id: Any, key: Any, **kwargs: Any) -> bytes:
        self.fetched.append(str(key))
        return self._objects.get(str(key), b'')


@pytest.fixture
def scanner() -> VirusScannerPort:
    return VirusScanner(enabled=False)


@pytest.fixture
def scanner_with_storage() -> VirusScannerPort:
    """Scanner with object storage configured for fetching objects."""
    return VirusScanner(enabled=True, object_storage=_FakeObjectStorage())


class TestVirusScannerContract:
    async def test_disabled_scan_returns_clean(self, scanner: VirusScannerPort) -> None:
        result = await scanner.scan(COMPANY, 'object-key', bucket='documents')

        assert result is not None
        assert getattr(result, 'clean', False) is True

    async def test_scan_object_alias_behaves_like_scan(self, scanner: VirusScannerPort) -> None:
        result = await scanner.scan_object(COMPANY, 'object-key')

        assert getattr(result, 'clean', False) is True

    async def test_enabled_scan_with_object_storage_fetches_and_scans(
        self, scanner_with_storage: VirusScannerPort
    ) -> None:
        """When enabled and object_storage provided, scanner fetches object and scans it."""
        result = await scanner_with_storage.scan(
            COMPANY, 'company-a/documents/doc1/versions/v1/test.pdf'
        )

        assert result is not None
        assert getattr(result, 'clean', False) is True
        assert 'clean' in str(getattr(result, 'detail', '')).lower()
