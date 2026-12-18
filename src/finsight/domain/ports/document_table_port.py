"""Port for querying document tables for structured answer blocks.

This is a read-only port that wraps the existing DocumentTableRepository
with methods optimized for TableBlock construction.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.entities.document_table import DocumentTable


class DocumentTablePort(ABC):
    """Read-only document table interface for structured answer blocks."""

    @abstractmethod
    async def get(
        self,
        company_id: CompanyId,
        table_id: str,
        version_id: str | None = None,
    ) -> DocumentTable | None:
        """Return a document table by ID."""
        raise NotImplementedError

    @abstractmethod
    async def list_tables_for_citation(
        self,
        company_id: CompanyId,
        citation_table_ids: list[str],
    ) -> list[DocumentTable]:
        """Return document tables for the given table IDs from citations."""
        raise NotImplementedError


__all__ = ['DocumentTablePort']
