"""API entrypoint for Cost/Metering Read endpoints (Phase 2.6)."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from finsight.composition.container import get_container

from ._shared import _await
from .cost_helpers import (
    _build_daily_series_response,
    _build_model_rows_response,
    _build_reconciliation_response,
    _build_service_rows_response,
    _parse_month,
    cost_view_dependency,
)
from .cost_responses import (
    BudgetStatusResponse,
    DailyCostSeriesResponse,
    ModelCostListResponse,
    MonthlyCostSummaryResponse,
    MonthQueryParams,
    ServiceCostListResponse,
)

router = APIRouter(prefix='/cost', tags=['cost'])

_LOGGER = logging.getLogger(__name__)


async def _get_metering_read() -> Any:
    """Get the metering read adapter from the container."""
    container = get_container()
    metering_read = getattr(container, 'metering_read', None)
    if metering_read is None:
        raise HTTPException(status_code=500, detail='Cost data is temporarily unavailable.')
    return metering_read


async def _call_metering_read(
    principal: Any,
    method_name: str,
    year: int,
    month: int,
    error_detail: str,
) -> Any:
    """Call a method on the metering read adapter with error handling."""
    metering_read = await _get_metering_read()
    try:
        method = getattr(metering_read, method_name)
        return await _await(method(UUID(principal.company_id), year, month))
    except Exception as exc:
        _LOGGER.warning(
            '%s failed for company=%s month=%s-%s: %s',
            method_name,
            principal.company_id,
            year,
            month,
            exc,
        )
        raise HTTPException(status_code=500, detail=error_detail) from exc


@router.get('/summary', operation_id='get_cost_summary')
async def get_cost_summary(
    principal: Any = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> MonthlyCostSummaryResponse:
    """Get monthly cost summary for the authenticated company."""
    year, month = _parse_month(params.month)
    summary = await _call_metering_read(
        principal, 'get_monthly_summary', year, month, 'Failed to retrieve cost summary.'
    )

    return MonthlyCostSummaryResponse(
        contract_version=1,
        month=params.month,
        total_usd=str(summary.total_usd),
        budget_usd=str(summary.budget_usd) if summary.budget_usd is not None else None,
        budget_used_pct=summary.budget_used_pct,
        currency=summary.currency,
        questions_answered=summary.questions_answered,
        documents_processed=summary.documents_processed,
        cost_per_question_usd=str(summary.cost_per_question_usd)
        if summary.cost_per_question_usd is not None
        else None,
    )


@router.get('/by-service', operation_id='get_cost_by_service')
async def get_cost_by_service(
    principal: Any = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> ServiceCostListResponse:
    """Get cost breakdown by service for the authenticated company."""
    year, month = _parse_month(params.month)
    rows = await _call_metering_read(
        principal, 'get_service_breakdown', year, month, 'Failed to retrieve service breakdown.'
    )

    total_usd, items = _build_service_rows_response(params.month, rows)

    return ServiceCostListResponse(
        contract_version=1,
        month=params.month,
        items=items,
        total_usd=total_usd,
    )


@router.get('/by-model', operation_id='get_cost_by_model')
async def get_cost_by_model(
    principal: Any = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> ModelCostListResponse:
    """Get cost breakdown by model for the authenticated company."""
    year, month = _parse_month(params.month)
    rows = await _call_metering_read(
        principal, 'get_model_breakdown', year, month, 'Failed to retrieve model breakdown.'
    )

    total_usd, items = _build_model_rows_response(params.month, rows)

    return ModelCostListResponse(
        contract_version=1,
        month=params.month,
        items=items,
        total_usd=total_usd,
    )


@router.get('/daily', operation_id='get_cost_daily')
async def get_cost_daily(
    principal: Any = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> DailyCostSeriesResponse:
    """Get daily cost series for the authenticated company."""
    year, month = _parse_month(params.month)
    points = await _call_metering_read(
        principal, 'get_daily_series', year, month, 'Failed to retrieve daily series.'
    )

    items = _build_daily_series_response(params.month, points)

    return DailyCostSeriesResponse(
        contract_version=1,
        month=params.month,
        items=items,
    )


@router.get('/budget', operation_id='get_cost_budget')
async def get_cost_budget(
    principal: Any = Depends(cost_view_dependency),
    params: MonthQueryParams = Query(),
) -> BudgetStatusResponse:
    """Get budget status for the authenticated company."""
    year, month = _parse_month(params.month)
    status = await _call_metering_read(
        principal, 'get_budget_status', year, month, 'Failed to retrieve budget status.'
    )

    return BudgetStatusResponse(
        contract_version=1,
        month=params.month,
        monthly_budget_usd=str(status.monthly_budget_usd)
        if status.monthly_budget_usd is not None
        else None,
        current_spend_usd=str(status.current_spend_usd),
        remaining_usd=str(status.remaining_usd) if status.remaining_usd is not None else None,
        percent_used=status.percent_used,
        is_over_budget=status.is_over_budget,
        reconcile_tolerance_percent=status.reconcile_tolerance_percent,
        reconciliation=_build_reconciliation_response(status.reconciliation),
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


__all__ = [
    '_install_cost_openapi_schema',
    'cost_view_dependency',
    'get_container',
    'router',
]
