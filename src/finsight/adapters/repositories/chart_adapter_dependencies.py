"""Injected dependency bundle for :class:`PostgresChartRepository`.

The dataclass is the only public surface; the callable contracts it references
live in ``_chart_adapter_protocols``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from ._chart_adapter_protocols import (
        _BuildExportMetadataFnProtocol,
        _ChartSeriesBuilderProtocol,
        _ChartVarianceResolverFactoryProtocol,
        _GetCompanyNameFnProtocol,
        _SourceDocumentsFnProtocol,
        _VersionIndexFnProtocol,
    )


@dataclass
class ChartAdapterDependencies:
    """Injected dependencies for the chart adapter."""

    chart_specs: Mapping[str, Any] | None = None
    chart_series_builder: _ChartSeriesBuilderProtocol | None = None
    chart_variance_resolver_factory: _ChartVarianceResolverFactoryProtocol | None = None
    version_index_fn: _VersionIndexFnProtocol | None = None
    source_documents_fn: _SourceDocumentsFnProtocol | None = None
    get_company_name_fn: _GetCompanyNameFnProtocol | None = None
    build_export_metadata_fn: _BuildExportMetadataFnProtocol | None = None
    kpi_repo: Any = None
    metric_repo: Any = None
    doc_repo: Any = None
