"""Ingestion step that converts reader output into canonical Metric entities."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .metric_normalizer import MetricNormalizer

if TYPE_CHECKING:
    from collections.abc import Sequence


class NormalizeMetricsStep:
    """Normalize extraction output before metrics are persisted."""

    def __init__(self, *, enabled: bool = True, normalizer: MetricNormalizer | None = None) -> None:
        self._enabled = bool(enabled)
        self._normalizer = normalizer or MetricNormalizer()

    @property
    def enabled(self) -> bool:
        """Whether normalization is active."""
        return self._enabled

    @classmethod
    def from_config(cls, config: Any) -> NormalizeMetricsStep:
        """Build the step from the typed metric_normalization config section."""
        section = getattr(config, 'metric_normalization', None) if config is not None else None
        enabled = getattr(section, 'enabled', True) if section is not None else True
        return cls(enabled=bool(enabled))

    def run(
        self,
        *,
        reader_result: Any,
        company_id: str,
        document_id: str | None = None,
        version_id: str | None = None,
        period: str | None = None,
        currency: str | None = None,
        units: str | None = None,
        category: str | None = None,
        metrics: Sequence[Any] | None = None,
    ) -> list[Any]:
        """Return Metrics when enabled, or the raw extraction output when disabled."""
        if not self._enabled:
            return list(metrics or [])
        return self._normalizer.normalize(
            reader_result,
            company_id=company_id,
            document_id=document_id,
            version_id=version_id,
            period=period,
            currency=currency,
            units=units,
            category=category,
            metrics=metrics,
        )
