"""API entrypoint for chart series (Phase 2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from finsight.application.chart_series_builder import ChartSeriesBuilder
from finsight.application.chart_variance_resolver import ChartVarianceResolver
from finsight.application.kpi_visibility_filter import KpiVisibilityFilter
from finsight.composition.container import get_container
from finsight.core.config import get_config, load_config
from finsight.core.config.loader import ConfigError
from finsight.core.config.models.chart_spec import ChartType  # noqa: TC001

from ._chart_helpers import (
    _prepare_rows as _prepare_rows_helper,
)
from ._chart_helpers import (
    _source_documents as _source_documents_helper,
)
from ._chart_helpers import (
    _version_index as _version_index_helper,
)
from ._shared import _await, _get
from .action_permission import ActionPermission
from .api_principal import ApiPrincipal  # noqa: TC001
from .charts_response import (
    ChartCatalogueResponse,
    ChartDataset,
    ChartResponse,
    ChartSpecSummary,
    ExportMetadata,
    VarianceRow,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from finsight.core.config.models.chart_spec import ChartSpec

router = APIRouter(prefix='/charts', tags=['charts'])
kpi_view_dependency = ActionPermission('kpi_view')


class _ChartQueryParams(BaseModel):
    """Query parameters for the chart endpoint, bounded by the resolved spec."""

    chart_type: ChartType | None = None
    kpi_code: list[str] | None = None
    periods: list[int] | None = None
    breakdown_key: str | None = None
    breakdown_period: str | None = None
    period_from: str | None = None
    period_to: str | None = None

    model_config = ConfigDict(extra='forbid')


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _opaque_slug() -> str:
    """Return an opaque export slug that is not derived from company data."""

    return uuid4().hex[:12]


def _resolve_config() -> Any:
    try:
        return get_config()
    except ConfigError:
        try:
            return load_config()
        except ConfigError as exc:
            raise HTTPException(
                status_code=500, detail='Service configuration is unavailable.'
            ) from exc


def _load_chart_spec(chart_id: str) -> ChartSpec:
    config = _resolve_config()
    charts_config = getattr(config, 'charts', None)
    specs = getattr(charts_config, 'specs', None)
    if specs is None:
        raise HTTPException(status_code=500, detail='Service configuration is unavailable.')
    spec = specs.get(chart_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f'Chart spec not found: {chart_id}')
    return cast('ChartSpec', spec)


def _spec_attr(spec: Any, name: str, default: Any = None) -> Any:
    """Read an attribute from a spec object or mapping."""

    value = getattr(spec, name, None)
    if value is None and isinstance(spec, dict):
        value = spec.get(name, default)
    return default if value is None else value


def _validate_overrides(spec: ChartSpec, params: _ChartQueryParams) -> None:
    if params.chart_type is not None and params.chart_type != spec.chart_type:
        raise HTTPException(status_code=400, detail='chart_type override not allowed by spec.')
    for code in params.kpi_code or ():
        if code not in spec.kpi_codes:
            raise HTTPException(status_code=400, detail=f'kpi_code not allowed by spec: {code}')
    allowed = set(spec.supported_periods) | set(spec.periods_selectable)
    max_periods = max(spec.periods_selectable) if spec.periods_selectable else 0
    if len(params.periods or ()) > max_periods or any(
        period not in allowed for period in params.periods or ()
    ):
        raise HTTPException(status_code=400, detail='periods not allowed by spec.')
    if params.breakdown_key is not None and params.breakdown_key not in spec.breakdown_keys:
        raise HTTPException(status_code=400, detail='breakdown_key not allowed by spec.')


def _build_filters(kpi_codes: Sequence[str], params: _ChartQueryParams) -> dict[str, Any]:
    filters: dict[str, Any] = {'kpi_codes': list(kpi_codes)}
    if params.period_from:
        filters['period_from'] = params.period_from
    if params.period_to:
        filters['period_to'] = params.period_to
    return filters


def _row_period(row: Mapping[str, Any]) -> str:
    return _text(row.get('chart_period')) or _text(row.get('period')) or ''


def _select_periods(rows: list[dict[str, Any]], params: _ChartQueryParams) -> list[dict[str, Any]]:
    selected = rows
    if params.periods:
        available = sorted({_row_period(row) for row in selected} - {''})
        keep = set(available[-max(params.periods) :])
        selected = [row for row in selected if _row_period(row) in keep]
    if params.breakdown_period:
        wanted = params.breakdown_period
        selected = [
            row for row in selected if wanted in (_row_period(row), _text(row.get('period')) or '')
        ]
    return selected


async def _get_company_name(container: Any, company_id: str) -> str:
    doc_repo = getattr(container, 'document_repository', None)
    if doc_repo is not None and callable(getattr(doc_repo, 'get_company', None)):
        company = await _await(doc_repo.get_company(company_id))
        name = _text(_get(company, 'name', 'company_name', 'display_name'))
        if name is not None:
            return name
    return company_id


async def _visible_rows(
    container: Any,
    company_id: str,
    principal: ApiPrincipal,
    filters: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[Any]]:
    doc_repo = getattr(container, 'document_repository', None)
    versions: list[Any] = []
    if doc_repo is not None and callable(getattr(doc_repo, 'list_document_versions', None)):
        versions = list(await _await(doc_repo.list_document_versions(company_id)) or ())
    kpi_repo = getattr(container, 'kpi_repository', None)
    if kpi_repo is None:
        raise HTTPException(status_code=500, detail='KPI data is temporarily unavailable.')
    rows = list(await _await(kpi_repo.get_current(company_id, filters)) or ())
    visibility = KpiVisibilityFilter(
        category_permissions=principal.category_permissions,
        access_scope=principal.access_scope,
    )
    return visibility.filter(rows, versions), versions


def _version_index(versions: Sequence[Any]) -> dict[str, dict[str, str]]:
    return _version_index_helper(versions)


def _prepare_rows(
    rows: Sequence[dict[str, Any]],
    versions: Sequence[Any],
    breakdown_key: str | None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]]]:
    index = _version_index(versions)
    prepared = _prepare_rows_helper(list(rows), versions, breakdown_key, index)
    return prepared, index


def _source_documents(
    rows: Sequence[dict[str, Any]],
    versions: Sequence[Any],
    index: Mapping[str, dict[str, str]],
) -> list[dict[str, str]]:
    return _source_documents_helper(rows, versions, index)


def _build_export_metadata(
    company_name: str,
    labels: Sequence[str],
    datasets: Sequence[ChartDataset],
    source_documents: Sequence[dict[str, str]],
) -> ExportMetadata:
    return ExportMetadata(
        generated_at=_utc_now().strftime('%Y-%m-%dT%H:%M:%SZ'),
        company_name=company_name,
        company_slug=_opaque_slug(),
        period_range=f'{labels[0]} to {labels[-1]}' if labels else 'unknown',
        currency=datasets[0].currency if datasets else '',
        units=datasets[0].units if datasets else '',
        source_document_list=list(source_documents),
    )


def _serialize_response(
    chart_id: str, series: dict[str, Any], export: ExportMetadata
) -> ChartResponse:
    return ChartResponse(
        contract_version=1,
        chart_id=chart_id,
        labels=list(series['labels']),
        datasets=[ChartDataset(**item) for item in series['datasets']],
        variance_rows=[VarianceRow(**item) for item in series['variance_rows']],
        reason=series['reason'],
        export=export,
    )


@router.get('/{chart_id}', operation_id='get_chart', response_model=ChartResponse)
async def get_chart(
    chart_id: str,
    principal: ApiPrincipal = Depends(kpi_view_dependency),
    params: _ChartQueryParams = Query(),
) -> ChartResponse:
    """Get chart series for the authenticated company."""
    if 'kpi_view' not in principal.role_actions:
        raise HTTPException(status_code=403, detail='You do not have permission to view charts.')
    spec = _load_chart_spec(chart_id)
    _validate_overrides(spec, params)
    kpi_codes = list(params.kpi_code or spec.kpi_codes)
    breakdown_key = params.breakdown_key or (
        spec.breakdown_keys[0]
        if spec.chart_type == 'breakdown_bar' and spec.breakdown_keys
        else None
    )
    container = get_container()
    rows, versions = await _visible_rows(
        container, principal.company_id, principal, _build_filters(kpi_codes, params)
    )
    if params.breakdown_period:
        available = {_row_period(row) for row in rows} - {''}
        if params.breakdown_period not in available:
            raise HTTPException(status_code=400, detail='breakdown_period not found in data.')
    rows, index = _prepare_rows(_select_periods(rows, params), versions, breakdown_key)

    variance_kpi_codes = list(kpi_codes) if spec.diverging else []
    if variance_kpi_codes:
        metric_repo = getattr(container, 'metric_repository', None)
        if metric_repo is not None:
            resolver = ChartVarianceResolver(metric_repo)
            rows = await resolver.enrich(principal.company_id, rows, variance_kpi_codes)

    series = ChartSeriesBuilder().build(
        rows,
        kpi_codes=kpi_codes,
        polarity=spec.polarity,
        breakdown_key=breakdown_key,
        variance_kpi_codes=variance_kpi_codes,
    )
    datasets = [ChartDataset(**item) for item in series['datasets']]
    export = _build_export_metadata(
        await _get_company_name(container, principal.company_id),
        series['labels'],
        datasets,
        _source_documents(rows, versions, index),
    )
    return _serialize_response(chart_id, series, export)


@dataclass(frozen=True)
class _CatalogueContext:
    """Typed bundle of per-request catalogue dependencies."""

    principal: ApiPrincipal
    versions: list[Any]
    kpi_repository: Any
    visibility: KpiVisibilityFilter


def _spec_fields(
    spec: Any, chart_id: Any
) -> tuple[Any, Any, list[Any], list[Any], list[Any], list[Any]]:
    spec_chart_id = _spec_attr(spec, 'chart_id', chart_id)
    chart_type = _spec_attr(spec, 'chart_type')
    kpi_codes = list(_spec_attr(spec, 'kpi_codes', []) or ())
    supported_periods = list(_spec_attr(spec, 'supported_periods', []) or ())
    periods_selectable = list(_spec_attr(spec, 'periods_selectable', []) or ())
    breakdown_keys = list(_spec_attr(spec, 'breakdown_keys', []) or ())
    return (
        spec_chart_id,
        chart_type,
        kpi_codes,
        supported_periods,
        periods_selectable,
        breakdown_keys,
    )


async def _visible_kpi_codes(
    kpi_codes: list[Any],
    kpi_repository: Any,
    company_id: str,
    versions: list[Any],
    visibility: KpiVisibilityFilter,
) -> list[Any]:
    if not kpi_codes:
        return []
    rows: list[dict[str, Any]] = []
    if kpi_repository is not None and callable(getattr(kpi_repository, 'get_current', None)):
        fetched = await _await(
            kpi_repository.get_current(company_id, {'kpi_codes': list(kpi_codes)})
        )
        rows = [dict(row) for row in (fetched or ())]
    visible_rows = visibility.filter(rows, versions)
    return [code for code in kpi_codes if any(row.get('kpi_code') == code for row in visible_rows)]


async def _catalogue_item_for_spec(
    spec: Any,
    chart_id: Any,
    context: Any,
) -> ChartSpecSummary | None:
    principal = context.principal
    versions = context.versions
    kpi_repository = context.kpi_repository
    visibility = context.visibility
    spec_chart_id, chart_type, kpi_codes, supported_periods, periods_selectable, breakdown_keys = (
        _spec_fields(spec, chart_id)
    )
    if not kpi_codes:
        return None
    visible_codes = await _visible_kpi_codes(
        kpi_codes, kpi_repository, principal.company_id, versions, visibility
    )
    if not visible_codes:
        return None
    return ChartSpecSummary(
        chart_id=str(spec_chart_id),
        chart_type=chart_type,
        kpi_codes=visible_codes,
        supported_periods=supported_periods,
        periods_selectable=periods_selectable,
        breakdown_keys=breakdown_keys,
    )


@router.get('', operation_id='list_charts', response_model=ChartCatalogueResponse)
async def list_charts(
    principal: ApiPrincipal = Depends(kpi_view_dependency),
) -> ChartCatalogueResponse:
    """List configured chart specs visible to the authenticated role."""
    if 'kpi_view' not in principal.role_actions:
        raise HTTPException(status_code=403, detail='You do not have permission to view charts.')

    config = _resolve_config()

    charts_config = getattr(config, 'charts', None)
    specs = getattr(charts_config, 'specs', None)
    if not isinstance(specs, dict):
        raise HTTPException(status_code=500, detail='Service configuration is unavailable.')

    container = get_container()
    document_repository = getattr(container, 'document_repository', None)
    kpi_repository = getattr(container, 'kpi_repository', None)

    versions: list[Any] = []
    if document_repository is not None and callable(
        getattr(document_repository, 'list_document_versions', None)
    ):
        versions = list(
            await _await(document_repository.list_document_versions(principal.company_id)) or ()
        )

    visibility = KpiVisibilityFilter(
        category_permissions=principal.category_permissions,
        access_scope=principal.access_scope,
    )

    context = _CatalogueContext(
        principal=principal,
        versions=versions,
        kpi_repository=kpi_repository,
        visibility=visibility,
    )

    items: list[ChartSpecSummary] = []
    for chart_id, spec in specs.items():
        item = await _catalogue_item_for_spec(spec, chart_id, context)
        if item is not None:
            items.append(item)

    return ChartCatalogueResponse(contract_version=1, items=items)


__all__ = ['kpi_view_dependency', 'router']
