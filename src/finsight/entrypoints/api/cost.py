"""API entrypoint for Cost/Metering Read endpoints (Phase 2.6)."""

from __future__ import annotations

import logging
import re
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from finsight.composition.container import get_container

from ._shared import _await
from .action_permission import ActionPermission
from .api_principal import ApiPrincipal  # noqa: TC001

router = APIRouter(prefix='/cost', tags=['cost'])
cost_view_dependency = ActionPermission('view_cost')


# ----------------------------------------------------------------------
# Request/Response Models
# ----------------------------------------------------------------------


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


class BudgetStatusResponse(BaseModel):
    """Response for GET /cost/budget."""

    contract_version: int = 1
    month: str
    monthly_budget_usd: str | None
    current_spend_usd: str
    remaining_usd: str | None
    percent_used: float | None
    is_over_budget: bool

    model_config = ConfigDict(extra='forbid')


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


_MONTH_PATTERN = re.compile(r'^(\d{4})-(\d{2})$')
_MIN_MONTH = 1
_MAX_MONTH = 12


def _parse_month(month: str) -> tuple[int, int]:
    """Parse and validate YYYY-MM month string."""
    match = _MONTH_PATTERN.match(month)
    if not match:
        raise HTTPException(status_code=422, detail='Invalid month format. Use YYYY-MM.')
    year = int(match.group(1))
    month_int = int(match.group(2))
    if not _MIN_MONTH <= month_int <= _MAX_MONTH:
        raise HTTPException(status_code=422, detail='Month must be between 01 and 12.')
    return year, month_int


def _decimal_str(value: Any) -> str:
    """Convert Decimal or numeric to string."""
    if value is None:
        return '0'
    return str(value)


async def _get_metering_read() -> Any:
    """Get the metering read adapter from the container."""
    container = get_container()
    metering_read = getattr(container, 'metering_read', None)
    if metering_read is None:
        raise HTTPException(status_code=500, detail='Cost data is temporarily unavailable.')
    return metering_read


# ----------------------------------------------------------------------
# Endpoints
# ----------------------------------------------------------------------


@router.get('/summary', operation_id='get_cost_summary')
async def get_cost_summary(
    principal: ApiPrincipal = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> MonthlyCostSummaryResponse:
    """Get monthly cost summary for the authenticated company."""
    year, month = _parse_month(params.month)
    metering_read = await _get_metering_read()

    try:
        summary = await _await(
            metering_read.get_monthly_summary(UUID(principal.company_id), year, month)
        )
    except Exception as exc:
        _LOGGER.warning(
            'cost summary failed for company=%s month=%s-%s: %s',
            principal.company_id,
            year,
            month,
            exc,
        )
        raise HTTPException(status_code=500, detail='Failed to retrieve cost summary.') from exc

    return MonthlyCostSummaryResponse(
        contract_version=1,
        month=params.month,
        total_usd=_decimal_str(summary.total_usd),
        budget_usd=_decimal_str(summary.budget_usd) if summary.budget_usd is not None else None,
        budget_used_pct=summary.budget_used_pct,
        currency=summary.currency,
    )


@router.get('/by-service', operation_id='get_cost_by_service')
async def get_cost_by_service(
    principal: ApiPrincipal = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> ServiceCostListResponse:
    """Get cost breakdown by service for the authenticated company."""
    year, month = _parse_month(params.month)
    metering_read = await _get_metering_read()

    try:
        rows = await _await(
            metering_read.get_service_breakdown(UUID(principal.company_id), year, month)
        )
    except Exception as exc:
        _LOGGER.warning(
            'cost by-service failed for company=%s month=%s-%s: %s',
            principal.company_id,
            year,
            month,
            exc,
        )
        raise HTTPException(
            status_code=500, detail='Failed to retrieve service breakdown.'
        ) from exc

    total_usd = sum(row.cost_usd for row in rows)
    items = [
        ServiceCostRowResponse(
            service=row.service,
            usage=row.usage,
            cost_usd=_decimal_str(row.cost_usd),
            share_pct=row.share_pct,
        )
        for row in rows
    ]

    return ServiceCostListResponse(
        contract_version=1,
        month=params.month,
        items=items,
        total_usd=_decimal_str(total_usd),
    )


@router.get('/by-model', operation_id='get_cost_by_model')
async def get_cost_by_model(
    principal: ApiPrincipal = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> ModelCostListResponse:
    """Get cost breakdown by model for the authenticated company."""
    year, month = _parse_month(params.month)
    metering_read = await _get_metering_read()

    try:
        rows = await _await(
            metering_read.get_model_breakdown(UUID(principal.company_id), year, month)
        )
    except Exception as exc:
        _LOGGER.warning(
            'cost by-model failed for company=%s month=%s-%s: %s',
            principal.company_id,
            year,
            month,
            exc,
        )
        raise HTTPException(status_code=500, detail='Failed to retrieve model breakdown.') from exc

    total_usd = sum(row.cost_usd for row in rows)
    items = [
        ModelCostRowResponse(
            model=row.model,
            used_for=row.used_for,
            calls=row.calls,
            tokens_in=row.tokens_in,
            tokens_out=row.tokens_out,
            cost_usd=_decimal_str(row.cost_usd),
        )
        for row in rows
    ]

    return ModelCostListResponse(
        contract_version=1,
        month=params.month,
        items=items,
        total_usd=_decimal_str(total_usd),
    )


@router.get('/daily', operation_id='get_cost_daily')
async def get_cost_daily(
    principal: ApiPrincipal = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> DailyCostSeriesResponse:
    """Get daily cost series for the authenticated company."""
    year, month = _parse_month(params.month)
    metering_read = await _get_metering_read()

    try:
        points = await _await(
            metering_read.get_daily_series(UUID(principal.company_id), year, month)
        )
    except Exception as exc:
        _LOGGER.warning(
            'cost daily failed for company=%s month=%s-%s: %s',
            principal.company_id,
            year,
            month,
            exc,
        )
        raise HTTPException(status_code=500, detail='Failed to retrieve daily series.') from exc

    items = [
        DailyCostPointResponse(
            date=point.date,
            cost_usd=_decimal_str(point.cost_usd),
        )
        for point in points
    ]

    return DailyCostSeriesResponse(
        contract_version=1,
        month=params.month,
        items=items,
    )


@router.get('/budget', operation_id='get_cost_budget')
async def get_cost_budget(
    principal: ApiPrincipal = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> BudgetStatusResponse:
    """Get budget status for the authenticated company."""
    year, month = _parse_month(params.month)
    metering_read = await _get_metering_read()

    try:
        status = await _await(
            metering_read.get_budget_status(UUID(principal.company_id), year, month)
        )
    except Exception as exc:
        _LOGGER.warning(
            'cost budget failed for company=%s month=%s-%s: %s',
            principal.company_id,
            year,
            month,
            exc,
        )
        raise HTTPException(status_code=500, detail='Failed to retrieve budget status.') from exc

    return BudgetStatusResponse(
        contract_version=1,
        month=params.month,
        monthly_budget_usd=_decimal_str(status.monthly_budget_usd)
        if status.monthly_budget_usd is not None
        else None,
        current_spend_usd=_decimal_str(status.current_spend_usd),
        remaining_usd=_decimal_str(status.remaining_usd)
        if status.remaining_usd is not None
        else None,
        percent_used=status.percent_used,
        is_over_budget=status.is_over_budget,
    )


# ----------------------------------------------------------------------
# OpenAPI Schema Enhancement
# ----------------------------------------------------------------------


def _flatten_optional_query_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Flatten optional query parameter schemas for OpenAPI."""
    variants = schema.get('anyOf')
    if not isinstance(variants, list):
        return schema
    concrete = next((variant for variant in variants if variant.get('type') != 'null'), None)
    if concrete is None:
        return schema
    extras = {key: value for key, value in schema.items() if key != 'anyOf'}
    return {**concrete, **extras}


def _install_cost_openapi_schema(app: Any, config: Any) -> None:
    """Publish config-derived cost page-size bounds in the OpenAPI schema."""
    base_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema: dict[str, Any] = base_openapi()
        metering_config = getattr(config, 'metering', None)
        if metering_config is not None:
            for endpoint in (
                '/cost/summary',
                '/cost/by-service',
                '/cost/by-model',
                '/cost/daily',
                '/cost/budget',
            ):
                if endpoint in schema['paths']:
                    parameters = schema['paths'][endpoint]['get']['parameters']
                    for parameter in parameters:
                        parameter['schema'] = _flatten_optional_query_schema(parameter['schema'])
        return schema

    app.openapi = openapi


_LOGGER = logging.getLogger(__name__)


__all__ = [
    '_install_cost_openapi_schema',
    'cost_view_dependency',
    'router',
]
