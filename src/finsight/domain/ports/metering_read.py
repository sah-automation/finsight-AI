"""Port for reading metering/cost data."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from finsight.domain.value_objects.cost_summary import (
        BudgetStatus,
        DailyCostPoint,
        ModelCostRow,
        MonthlyCostSummary,
        ServiceCostRow,
    )


class MeteringRead(ABC):
    """Interface for reading aggregated cost/metering data.

    All methods are scoped to a single company (company isolation via
    partition key). Implementations must not leak data across companies.
    """

    @abstractmethod
    async def get_monthly_summary(
        self, company_id: object, year: int, month: int
    ) -> MonthlyCostSummary:
        """Return spend, answered Question and processed Document counts for the month."""

    @abstractmethod
    async def get_service_breakdown(
        self, company_id: object, year: int, month: int
    ) -> list[ServiceCostRow]:
        """Return costs aggregated by service with share percentages."""

    @abstractmethod
    async def get_model_breakdown(
        self, company_id: object, year: int, month: int
    ) -> list[ModelCostRow]:
        """Return costs aggregated by model with token counts."""

    @abstractmethod
    async def get_daily_series(
        self, company_id: object, year: int, month: int
    ) -> list[DailyCostPoint]:
        """Return daily spend for each calendar day in the month (28-31 points)."""

    @abstractmethod
    async def get_budget_status(self, company_id: object, year: int, month: int) -> BudgetStatus:
        """Return budget status, over-budget flag and provider-bill reconciliation."""


# Aliases
CostReadPort = MeteringRead
MeteringReadPort = MeteringRead
MeteringQuery = MeteringRead
CostQueryPort = MeteringRead

__all__ = [
    'CostQueryPort',
    'CostReadPort',
    'MeteringQuery',
    'MeteringRead',
    'MeteringReadPort',
]
