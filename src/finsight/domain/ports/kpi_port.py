"""Port for querying code-computed KPI rows for structured answer blocks.

This is a read-only port that wraps the existing KpiRepository with methods
optimized for structured answer block construction.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId

KpiRow = dict[str, Any]
KpiRows = list[KpiRow]


class KpiPort(ABC):
    """Read-only KPI store interface for structured answer blocks."""

    @abstractmethod
    async def list(
        self,
        company_id: CompanyId,
        kpi_codes: Sequence[str],
        periods: Sequence[str] | None = None,
    ) -> KpiRows:
        """Return current rows for KPI codes in declared periods."""
        raise NotImplementedError


__all__ = ['KpiPort', 'KpiRow', 'KpiRows']
