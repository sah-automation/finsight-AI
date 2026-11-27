"""Chart API response models (Phase 2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from finsight.core.config.models.chart_spec import ChartType  # noqa: TC001


class SourceDocument(BaseModel):
    """Source document entry in export metadata."""

    model_config = ConfigDict(extra='forbid', title='SourceDocument')

    title: str
    version: str


class ChartPoint(BaseModel):
    """Single point in a chart dataset."""

    model_config = ConfigDict(extra='forbid', title='ChartPoint')

    value: str | None
    period: str
    chart_period: str
    source_citations: list[str]
    computation_status: Literal['computed', 'estimated', 'needs_review']
    display_label: Literal['Draft', 'Estimated', 'Updating'] | None
    change: str | None
    change_direction: Literal['good', 'bad'] | None
    share: str | None
    reason: str | None


class ChartDataset(BaseModel):
    """Chart dataset response."""

    model_config = ConfigDict(extra='forbid', title='ChartDataset')

    series_type: Literal['kpi', 'forecast', 'anomaly']
    label: str
    currency: str
    units: str
    period: str
    data: list[str | None]
    points: list[ChartPoint]


class VarianceRow(BaseModel):
    """Variance row for budget vs actual charts."""

    model_config = ConfigDict(extra='forbid', title='VarianceRow')

    name: str
    actual: str | None
    budget: str | None
    variance: str | None
    favourable: bool


class ExportMetadata(BaseModel):
    """Export metadata for chart export."""

    model_config = ConfigDict(extra='forbid', title='ExportMetadata')

    generated_at: str = Field(..., json_schema_extra={'format': 'date-time'})
    company_name: str
    company_slug: str
    period_range: str
    currency: str
    units: str
    source_document_list: list[SourceDocument]


class ChartResponse(BaseModel):
    """Response for GET /charts/{chart_id}."""

    model_config = ConfigDict(extra='forbid')

    contract_version: Literal[1] = Field(..., json_schema_extra={'enum': [1]})
    chart_id: str
    labels: list[str]
    datasets: list[ChartDataset]
    variance_rows: list[VarianceRow]
    reason: str | None
    export: ExportMetadata


class ChartSpecSummary(BaseModel):
    """Summary of one configured chart spec for the catalogue endpoint."""

    model_config = ConfigDict(extra='forbid', title='ChartSpecSummary')

    chart_id: str
    chart_type: ChartType
    kpi_codes: list[str]
    supported_periods: list[int]
    periods_selectable: list[int]
    breakdown_keys: list[str]


class ChartCatalogueResponse(BaseModel):
    """Response for GET /charts."""

    model_config = ConfigDict(extra='forbid')

    contract_version: Literal[1] = Field(..., json_schema_extra={'enum': [1]})
    items: list[ChartSpecSummary]


__all__ = [
    'ChartCatalogueResponse',
    'ChartDataset',
    'ChartPoint',
    'ChartResponse',
    'ChartSpecSummary',
    'ExportMetadata',
    'SourceDocument',
    'VarianceRow',
]
