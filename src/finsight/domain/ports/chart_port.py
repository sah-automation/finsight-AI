"""Port for querying chart series data for structured answer blocks.

This port wraps the existing chart API logic to provide chart data
for structured answer blocks.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from finsight.core.types import CompanyId


class ChartPort(ABC):
    """Read-only chart data interface for structured answer blocks."""

    @abstractmethod
    async def get(
        self,
        company_id: CompanyId,
        chart_id: str,
        overrides: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return chart series data for the given chart spec.

        Returns a dict with keys matching ChartResponse:
        - labels: list[str]
        - datasets: list[dict] with series_type, label, currency, units, period, data, points
        - variance_rows: list[dict]
        - reason: str | None
        - export: dict with export metadata
        """
        raise NotImplementedError


__all__ = ['ChartPort']
