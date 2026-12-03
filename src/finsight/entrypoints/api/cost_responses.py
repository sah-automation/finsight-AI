"""Response models for Cost/Metering Read endpoints (Phase 2.6)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class MonthQueryParams(BaseModel):
    """Query parameters for month-based cost endpoints."""

    month: str = Field(
        pattern=r'^\d{4}-\d{2}$',
        description='Month in YYYY-MM format (e.g., 2026-11)',
    )

    model_config = ConfigDict(extra='forbid')


class MonthlyCostSummaryResponse(BaseModel):
    """Response for GET /cost/summary."""

    contract_version: int = 1
    month: str
    total_usd: str
    budget_usd: str | None
    budget_used_pct: float | None
    currency: str
    questions_answered: int
    documents_processed: int
    cost_per_question_usd: str | None

    model_config = ConfigDict(extra='forbid')


class ServiceCostRowResponse(BaseModel):
    """Single row in service breakdown."""

    service: str
    usage: int
    cost_usd: str
    share_pct: float

    model_config = ConfigDict(extra='forbid')


class ServiceCostListResponse(BaseModel):
    """Response for GET /cost/by-service."""

    contract_version: int = 1
    month: str
    items: list[ServiceCostRowResponse]
    total_usd: str

    model_config = ConfigDict(extra='forbid')


class ModelCostRowResponse(BaseModel):
    """Single row in model breakdown."""

    model: str
    used_for: str
    calls: int
    tokens_in: int
    tokens_out: int
    cost_usd: str

    model_config = ConfigDict(extra='forbid')


class ModelCostListResponse(BaseModel):
    """Response for GET /cost/by-model."""

    contract_version: int = 1
    month: str
    items: list[ModelCostRowResponse]
    total_usd: str

    model_config = ConfigDict(extra='forbid')


class DailyCostPointResponse(BaseModel):
    """Single point in daily series."""

    date: str
    cost_usd: str

    model_config = ConfigDict(extra='forbid')


class DailyCostSeriesResponse(BaseModel):
    """Response for GET /cost/daily."""

    contract_version: int = 1
    month: str
    items: list[DailyCostPointResponse]

    model_config = ConfigDict(extra='forbid')


class ReconciliationStatusResponse(BaseModel):
    """Measured gap between estimated spend and the provider bill."""

    estimated_total_usd: str
    provider_billed_usd: str | None
    gap_percent: float | None
    tolerance_percent: int | None
    within_tolerance: bool

    model_config = ConfigDict(extra='forbid')


class BudgetStatusResponse(BaseModel):
    """Response for GET /cost/budget."""

    contract_version: int = 1
    month: str
    monthly_budget_usd: str | None
    current_spend_usd: str
    remaining_usd: str | None
    percent_used: float | None
    is_over_budget: bool
    reconcile_tolerance_percent: int | None = None
    reconciliation: ReconciliationStatusResponse | None = None

    model_config = ConfigDict(extra='forbid')


__all__ = [
    'BudgetStatusResponse',
    'DailyCostPointResponse',
    'DailyCostSeriesResponse',
    'ModelCostListResponse',
    'ModelCostRowResponse',
    'MonthQueryParams',
    'MonthlyCostSummaryResponse',
    'ReconciliationStatusResponse',
    'ServiceCostListResponse',
    'ServiceCostRowResponse',
]
