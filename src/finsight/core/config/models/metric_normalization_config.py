"""Configuration for reader-figure to Metric normalization."""

from __future__ import annotations

from .strict_base_model import StrictBaseModel


class MetricNormalizationConfig(StrictBaseModel):
    """Controls whether extracted figures become KPI-ready Metric entities."""

    enabled: bool = True
