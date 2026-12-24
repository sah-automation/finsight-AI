"""Contract: delete/retention flow purges ordered blocks by both retention windows."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from finsight.application.delete_document.delete_document import DeleteDocument
from finsight.core.types import CompanyId

COMPANY = CompanyId('company-a')


class _FakeOrderedBlockRepo:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def purge_expired_versions(self, company_id: CompanyId, retention_days: int) -> int:
        self.calls.append(('purge_expired_versions', (company_id, retention_days), {}))
        return 2

    async def purge_expired_deleted_documents(
        self,
        company_id: CompanyId,
        retention_days: int,
        *,
        document_ids: Any = (),
    ) -> int:
        self.calls.append(
            (
                'purge_expired_deleted_documents',
                (company_id, retention_days),
                {'document_ids': tuple(document_ids)},
            )
        )
        return 3

    async def purge_version_blocks(self, company_id: CompanyId, version_id: str) -> int:
        self.calls.append(('purge_version_blocks', (company_id, version_id), {}))
        return 4


class _FakeDocRepo:
    def __init__(self) -> None:
        self.versions = [SimpleNamespace(id='v1'), SimpleNamespace(id='v2')]

    async def list_document_versions(self, company_id: Any, document_id: Any, **kwargs: Any) -> Any:
        return list(self.versions)

    async def get_document(self, company_id: Any, document_id: Any, **kwargs: Any) -> Any:
        return SimpleNamespace(id=document_id, deleted_at=None)

    async def purge_document(self, company_id: Any, document_id: Any, **kwargs: Any) -> Any:
        return True


class TestOrderedBlockDeleteRetentionContract:
    def test_purge_expired_uses_both_config_retention_days(self) -> None:
        ordered_repo = _FakeOrderedBlockRepo()
        use_case = DeleteDocument(
            document_ordered_block_repository=ordered_repo,
            config=SimpleNamespace(
                documents=SimpleNamespace(
                    version_retention_days=365,
                    deleted_retention_days=30,
                )
            ),
        )

        asyncio.run(
            use_case.execute(
                {
                    'company_id': str(COMPANY),
                    'document_id': 'doc-a',
                    'action': 'purge_expired',
                }
            )
        )

        names = [call[0] for call in ordered_repo.calls]
        assert 'purge_expired_versions' in names
        assert 'purge_expired_deleted_documents' in names
        version_call = next(
            call for call in ordered_repo.calls if call[0] == 'purge_expired_versions'
        )
        deleted_call = next(
            call for call in ordered_repo.calls if call[0] == 'purge_expired_deleted_documents'
        )
        assert version_call[1] == (COMPANY, 365)
        assert deleted_call[1] == (COMPANY, 30)

    def test_permanent_purge_removes_all_ordered_blocks_for_document_versions(self) -> None:
        ordered_repo = _FakeOrderedBlockRepo()
        use_case = DeleteDocument(
            document_repository=_FakeDocRepo(),
            document_ordered_block_repository=ordered_repo,
            config=SimpleNamespace(
                documents=SimpleNamespace(
                    version_retention_days=365,
                    deleted_retention_days=30,
                )
            ),
        )

        asyncio.run(
            use_case.execute(
                {
                    'company_id': str(COMPANY),
                    'document_id': 'doc-a',
                    'action': 'purge',
                }
            )
        )

        purged_versions = [
            call[1][1] for call in ordered_repo.calls if call[0] == 'purge_version_blocks'
        ]
        assert purged_versions == ['v1', 'v2']
