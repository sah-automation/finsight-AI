"""PostgreSQL/Neon adapter implementing the ChartPort interface.

This wraps the existing chart API logic (ChartSeriesBuilder, ChartVarianceResolver, etc.)
to provide chart data for structured answer blocks.

All dependencies are injected via constructor to maintain clean architecture boundaries.
The adapter has no direct imports from application, composition, or entrypoints layers,
and never reads global config.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from finsight.adapters.base import BaseRepository
from finsight.adapters.repositories.chart_adapter_dependencies import (
    ChartAdapterDependencies,
)
from finsight.core.config.models.chart_spec import ChartSpec
from finsight.domain.ports.chart_port import ChartPort

if TYPE_CHECKING:
    from collections.abc import Mapping

    from finsight.core.types import CompanyId

_LOGGER = logging.getLogger(__name__)


class PostgresChartRepository(ChartPort, BaseRepository):
    """Read-only chart data adapter for structured answer blocks.

    All dependencies are injected via constructor to avoid import cycles and
    maintain clean architecture boundaries. Chart specs are resolved from the
    injected config or the injected ``chart_specs`` mapping — never from global
    config state.
    """

    def __init__(
        self,
        config: Any | None = None,
        deps: ChartAdapterDependencies | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._config = config
        self._specs: dict[str, ChartSpec] = {}
        self._deps = deps or ChartAdapterDependencies()

        if self._deps.chart_specs is not None:
            self._specs = self._convert_specs(self._deps.chart_specs)
        elif self._config is not None:
            specs = getattr(getattr(self._config, 'charts', None), 'specs', None)
            if specs is not None:
                self._specs = dict(specs)

    def _convert_specs(self, specs: Mapping[str, Any]) -> dict[str, ChartSpec]:
        """Convert plain dict specs to ChartSpec objects."""
        converted: dict[str, ChartSpec] = {}
        for key, value in specs.items():
            if isinstance(value, ChartSpec):
                converted[key] = value
            elif isinstance(value, dict):
                converted[key] = ChartSpec(
                    chart_id=value.get('chart_id', key),
                    chart_type=value.get('chart_type', 'trend_line'),
                    kpi_codes=value.get('kpi_codes', []),
                    supported_periods=value.get('supported_periods', []),
                    periods_selectable=value.get('periods_selectable', []),
                    breakdown_keys=value.get('breakdown_keys', []),
                    diverging=value.get('diverging', False),
                    polarity=value.get('polarity', 'higher_is_better'),
                )
        return converted

    def _load_specs(self) -> dict[str, ChartSpec]:
        """Return chart specs resolved from injected config/deps."""
        return self._specs

    def _build_filters(
        self,
        spec: ChartSpec,
        overrides: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        """Build filters from spec and overrides."""
        kpi_codes = (
            list(overrides.get('kpi_codes', spec.kpi_codes)) if overrides else list(spec.kpi_codes)
        )
        filters = {'kpi_codes': kpi_codes}
        if overrides and overrides.get('period_from'):
            filters['period_from'] = overrides['period_from']
        if overrides and overrides.get('period_to'):
            filters['period_to'] = overrides['period_to']
        return filters

    def _get_breakdown_key(
        self,
        spec: ChartSpec,
        overrides: Mapping[str, Any] | None,
    ) -> str | None:
        """Get breakdown key from overrides or spec."""
        if overrides and overrides.get('breakdown_key'):
            return str(overrides['breakdown_key'])
        if str(spec.chart_type) == 'breakdown_bar' and spec.breakdown_keys:
            return spec.breakdown_keys[0]
        return None

    def _apply_period_filters(
        self,
        rows: list[dict[str, Any]],
        overrides: Mapping[str, Any] | None,
    ) -> list[dict[str, Any]]:
        """Apply period selection and breakdown period filters."""
        if not overrides:
            return rows

        periods = overrides.get('periods')
        if periods:
            available = sorted(
                {row.get('chart_period') or row.get('period') or '' for row in rows} - {''}
            )
            if isinstance(periods, int):
                keep = set(available[-periods:]) if periods > 0 else set()
            elif isinstance(periods, list):
                keep = {str(p) for p in periods}
            else:
                keep = set()
            rows = [
                row for row in rows if (row.get('chart_period') or row.get('period') or '') in keep
            ]

        if overrides.get('breakdown_period'):
            wanted = overrides['breakdown_period']
            rows = [
                row
                for row in rows
                if wanted in (row.get('chart_period') or row.get('period') or '')
            ]
        return rows

    async def _enrich_variance(
        self,
        company_id: CompanyId,
        rows: list[dict[str, Any]],
        spec: ChartSpec,
        kpi_codes: list[str],
    ) -> list[dict[str, Any]]:
        """Enrich rows with variance data if diverging."""
        if not spec.diverging:
            return rows
        metric_repo = self._deps.metric_repo
        factory = self._deps.chart_variance_resolver_factory
        if metric_repo is None or factory is None:
            return rows
        resolver = factory(metric_repo)
        return await resolver.enrich(company_id, rows, list(kpi_codes))

    def _build_series(
        self,
        rows: list[dict[str, Any]],
        kpi_codes: list[str],
        spec: ChartSpec,
        breakdown_key: str | None,
        variance_kpi_codes: list[str],
    ) -> dict[str, Any] | None:
        """Build chart series from rows."""
        builder = self._deps.chart_series_builder
        if builder is None:
            return None
        return builder.build(
            rows,
            kpi_codes=kpi_codes,
            polarity=spec.polarity,
            breakdown_key=breakdown_key,
            variance_kpi_codes=variance_kpi_codes,
        )

    async def _get_versions(self, company_id: CompanyId) -> list[Any]:
        """Get document versions for source documents."""
        doc_repo = self._deps.doc_repo
        if doc_repo is None or not callable(getattr(doc_repo, 'list_document_versions', None)):
            return []
        return list(await doc_repo.list_document_versions(company_id) or [])

    async def _build_export(
        self,
        series: dict[str, Any],
        versions: list[Any],
        company_id: str,
    ) -> dict[str, Any] | None:
        """Build export metadata. Returns None when optional deps are not injected."""
        version_index_fn = self._deps.version_index_fn
        source_documents_fn = self._deps.source_documents_fn
        get_company_name_fn = self._deps.get_company_name_fn
        build_export_metadata_fn = self._deps.build_export_metadata_fn

        if not all(
            [version_index_fn, source_documents_fn, get_company_name_fn, build_export_metadata_fn]
        ):
            return None

        assert version_index_fn is not None
        assert source_documents_fn is not None
        assert get_company_name_fn is not None
        assert build_export_metadata_fn is not None

        index = version_index_fn(versions)
        source_docs = source_documents_fn(series['datasets'], versions, index)
        company_name = await get_company_name_fn(company_id=company_id)
        export_obj = build_export_metadata_fn(
            company_name, series['labels'], series['datasets'], source_docs
        )
        if hasattr(export_obj, 'to_dict'):
            return dict(export_obj.to_dict())
        return dict(export_obj)

    async def _prepare_rows(
        self,
        company_id: CompanyId,
        kpi_repo: Any,
        filters: dict[str, Any],
        spec: ChartSpec,
        overrides: Mapping[str, Any] | None,
    ) -> list[dict[str, Any]]:
        """Load current KPI rows, apply period filters and enrich variance."""
        rows = self._apply_period_filters(
            list(await kpi_repo.get_current(company_id, filters) or []), overrides
        )
        kpi_codes = list(filters['kpi_codes'])
        return await self._enrich_variance(company_id, rows, spec, kpi_codes)

    async def _build_payload(
        self,
        company_id: CompanyId,
        rows: list[dict[str, Any]],
        filters: dict[str, Any],
        spec: ChartSpec,
        overrides: Mapping[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Build series, export metadata and the final ChartPort payload."""
        kpi_codes = list(filters['kpi_codes'])
        series = self._build_series(
            rows,
            kpi_codes,
            spec,
            self._get_breakdown_key(spec, overrides),
            kpi_codes if spec.diverging else [],
        )
        if series is None:
            _LOGGER.warning('Chart adapter missing series builder for chart %s', spec.chart_id)
            return None
        versions = await self._get_versions(company_id)
        export = await self._build_export(series, versions, str(company_id))
        return self._series_payload(series, spec, kpi_codes, export)

    async def get(
        self,
        company_id: CompanyId,
        chart_id: str,
        overrides: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return chart series data for the given chart spec."""
        spec = self._load_specs().get(chart_id)
        if spec is None:
            return {}
        filters = self._build_filters(spec, overrides)
        kpi_repo = self._deps.kpi_repo
        if kpi_repo is None:
            _LOGGER.warning('Chart adapter missing injected kpi_repo for chart %s', chart_id)
            return {}
        rows = await self._prepare_rows(company_id, kpi_repo, filters, spec, overrides)
        payload = await self._build_payload(company_id, rows, filters, spec, overrides)
        return payload if payload is not None else {}

    def _series_payload(
        self, series: dict[str, Any], spec: ChartSpec, kpi_codes: list[str], export: Any
    ) -> dict[str, Any]:
        """Shape the built series into the ChartPort response."""
        return {
            'labels': series['labels'],
            'datasets': series['datasets'],
            'variance_rows': series['variance_rows'],
            'reason': series['reason'],
            'export': export,
            'chart_type': spec.chart_type,
            'kpi_codes': kpi_codes,
        }
