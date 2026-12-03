"""Shared helpers for Cost/Metering Read endpoints (Phase 2.6)."""

from __future__ import annotations

import logging
import re
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from finsight.composition.container import get_container
from finsight.core.types import Action

from ._shared import _await
from .action_permission import ActionPermission
from .api_principal import ApiPrincipal  # noqa: TC001
from .cost_responses import (
    DailyCostPointResponse,
    ModelCostRowResponse,
    ReconciliationStatusResponse,
    ServiceCostRowResponse,
)

_LOGGER = logging.getLogger(__name__)

cost_view_dependency = ActionPermission(Action.VIEW_COST)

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


async def _call_metering_read(
    principal: ApiPrincipal,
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


def _build_service_rows_response(month: str, rows: list[Any]) -> tuple[str, list[Any]]:
    """Build service cost list response items and total."""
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
    return _decimal_str(total_usd), items


def _build_model_rows_response(month: str, rows: list[Any]) -> tuple[str, list[Any]]:
    """Build model cost list response items and total."""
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
    return _decimal_str(total_usd), items


def _build_daily_series_response(month: str, points: list[Any]) -> list[Any]:
    """Build daily cost series response items."""
    return [
        DailyCostPointResponse(
            date=point.date,
            cost_usd=_decimal_str(point.cost_usd),
        )
        for point in points
    ]


def _build_reconciliation_response(status: Any) -> ReconciliationStatusResponse | None:
    """Serialize provider-bill reconciliation, preserving an absent bill."""
    if status is None:
        return None
    return ReconciliationStatusResponse(
        estimated_total_usd=str(status.estimated_total_usd),
        provider_billed_usd=str(status.provider_billed_usd)
        if status.provider_billed_usd is not None
        else None,
        gap_percent=status.gap_percent,
        tolerance_percent=status.tolerance_percent,
        within_tolerance=status.within_tolerance,
    )


__all__ = [
    '_build_daily_series_response',
    '_build_model_rows_response',
    '_build_reconciliation_response',
    '_build_service_rows_response',
    '_call_metering_read',
    '_decimal_str',
    '_get_metering_read',
    '_parse_month',
    'cost_view_dependency',
]
