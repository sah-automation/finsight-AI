"""PostgreSQL/Neon adapter implementing the KpiPort interface.

This wraps the existing KpiRepository with methods optimized for
structured answer block construction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from finsight.adapters.base import BaseRepository
from finsight.adapters.repositories.kpi_repository import KpiRepository as _KpiRepository
from finsight.domain.ports.kpi_port import KpiPort, KpiRows

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.core.types import CompanyId


class PostgresKpiRepository(KpiPort, BaseRepository):
    """Read-only KPI store adapter for structured answer blocks."""

    def __init__(self, config: Any | None = None, inner: Any | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._config = config
        self._inner = inner if inner is not None else _KpiRepository(config=config, **kwargs)

    async def list(
        self,
        company_id: CompanyId,
        kpi_codes: Sequence[str],
        periods: Sequence[str] | None = None,
    ) -> KpiRows:
        """Return current rows for KPI codes in declared periods."""
        filters: dict[str, Any] = {'kpi_codes': list(kpi_codes)}
        if periods is not None:
            filters['periods'] = list(periods)
        return await self._inner.get_current(company_id, filters=filters)
