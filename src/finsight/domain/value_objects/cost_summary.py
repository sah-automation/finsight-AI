"""Cost summary value objects for metering read API."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .reconciliation_status import ReconciliationStatus


@dataclass(frozen=True, slots=True)
class MonthlyCostSummary:
    """Monthly cost summary for a company."""

    total_usd: Decimal
    budget_usd: Decimal | None
    budget_used_pct: float | None
    currency: str
    questions_answered: int = 0
    documents_processed: int = 0
    cost_per_question_usd: Decimal | None = None

    @classmethod
    def zero(cls, currency: str = 'USD') -> MonthlyCostSummary:
        return cls(
            total_usd=Decimal('0'),
            budget_usd=None,
            budget_used_pct=None,
            currency=currency,
            questions_answered=0,
            documents_processed=0,
            cost_per_question_usd=None,
        )


@dataclass(frozen=True, slots=True)
class ServiceCostRow:
    """Cost breakdown row by service."""

    service: str
    usage: int
    cost_usd: Decimal
    share_pct: float


@dataclass(frozen=True, slots=True)
class ModelCostRow:
    """Cost breakdown row by model."""

    model: str
    used_for: str
    calls: int
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal


@dataclass(frozen=True, slots=True)
class DailyCostPoint:
    """Daily cost point for time series."""

    date: str  # YYYY-MM-DD
    cost_usd: Decimal


@dataclass(frozen=True, slots=True)
class BudgetStatus:
    """Budget status for a month."""

    monthly_budget_usd: Decimal | None
    current_spend_usd: Decimal
    remaining_usd: Decimal | None
    percent_used: float | None
    is_over_budget: bool
    reconcile_tolerance_percent: int | None = None
    reconciliation: ReconciliationStatus | None = None


# Type aliases for backwards compatibility
MonthlySummary = MonthlyCostSummary
ServiceBreakdown = ServiceCostRow
ModelBreakdown = ModelCostRow
DailySeries = DailyCostPoint
BudgetInfo = BudgetStatus

__all__ = [
    'BudgetInfo',
    'BudgetStatus',
    'DailyCostPoint',
    'DailySeries',
    'ModelBreakdown',
    'ModelCostRow',
    'MonthlyCostSummary',
    'MonthlySummary',
    'ReconciliationStatus',
    'ServiceBreakdown',
    'ServiceCostRow',
]
