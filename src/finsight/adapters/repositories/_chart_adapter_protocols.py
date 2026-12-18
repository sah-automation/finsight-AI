"""Dependency contracts for :class:`ChartAdapterDependencies`.

These private protocols keep the chart adapter decoupled from application,
composition and entrypoints layers. All implementations are injected by the
composition root. They are private implementation details of the deps module.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from finsight.core.types import CompanyId


class _ChartSeriesBuilderProtocol(Protocol):
    def build(
        self,
        rows: list[dict[str, Any]],
        *,
        kpi_codes: list[str],
        polarity: Any,
        breakdown_key: str | None,
        variance_kpi_codes: list[str],
    ) -> dict[str, Any]: ...


class _ChartVarianceResolverProtocol(Protocol):
    async def enrich(
        self,
        company_id: CompanyId,
        rows: list[dict[str, Any]],
        variance_kpi_codes: list[str],
    ) -> list[dict[str, Any]]: ...


class _ChartVarianceResolverFactoryProtocol(Protocol):
    """Parameter name matches ``ChartVarianceResolver.__init__`` for call compatibility."""

    def __call__(self, metric_repository: Any) -> _ChartVarianceResolverProtocol: ...


class _VersionIndexFnProtocol(Protocol):
    def __call__(self, versions: list[Any]) -> dict[str, Any]: ...


class _SourceDocumentsFnProtocol(Protocol):
    """Parameter names match ``_source_documents`` for call compatibility."""

    def __call__(
        self,
        rows: list[dict[str, Any]],
        versions: list[Any],
        index: dict[str, Any],
    ) -> list[dict[str, Any]]: ...


class _GetCompanyNameFnProtocol(Protocol):
    async def __call__(self, company_id: str) -> str: ...


class _BuildExportMetadataFnProtocol(Protocol):
    def __call__(
        self,
        company_name: str,
        labels: list[str],
        datasets: list[dict[str, Any]],
        source_documents: list[dict[str, Any]],
    ) -> Any: ...


__all__ = [
    '_BuildExportMetadataFnProtocol',
    '_ChartSeriesBuilderProtocol',
    '_ChartVarianceResolverFactoryProtocol',
    '_ChartVarianceResolverProtocol',
    '_GetCompanyNameFnProtocol',
    '_SourceDocumentsFnProtocol',
    '_VersionIndexFnProtocol',
]
