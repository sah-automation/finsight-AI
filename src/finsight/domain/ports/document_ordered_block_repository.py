"""Port for tenant-scoped persistence of ordered document blocks."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Iterable

    from finsight.core.types import CompanyId
    from finsight.domain.entities.document_ordered_block import DocumentOrderedBlock


class DocumentOrderedBlockRepository(Protocol):
    """Store and query ordered blocks with a chunk-to-block link."""

    async def upsert_version_blocks(
        self,
        company_id: CompanyId,
        blocks: Iterable[DocumentOrderedBlock],
    ) -> int:
        """Replace all blocks for one version atomically; return the saved count."""

    async def list_version_blocks(
        self,
        company_id: CompanyId,
        version_id: str,
        *,
        include_inactive: bool = False,
    ) -> list[DocumentOrderedBlock]:
        """Return ordered blocks for a version."""

    async def list_window(
        self,
        company_id: CompanyId,
        version_id: str,
        first_order: int,
        last_order: int,
        *,
        row_limit: int | None = None,
    ) -> list[DocumentOrderedBlock]:
        """Read only the inclusive ``block_order`` window from the indexed table."""

    async def count_version_blocks(self, company_id: CompanyId, version_id: str) -> int:
        """Return the number of blocks stored for one version."""

    async def purge_version_blocks(self, company_id: CompanyId, version_id: str) -> int:
        """Delete all blocks for one version; return the deleted row count."""

    async def purge_expired_versions(self, company_id: CompanyId, retention_days: int) -> int:
        """Delete blocks belonging to versions older than ``retention_days``."""

    async def purge_expired_deleted_documents(
        self,
        company_id: CompanyId,
        retention_days: int,
        *,
        document_ids: Iterable[str] = (),
    ) -> int:
        """Delete blocks of deleted documents older than ``retention_days``."""


__all__ = ['DocumentOrderedBlockRepository']
