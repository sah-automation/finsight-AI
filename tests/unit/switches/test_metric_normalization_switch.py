"""Switch tests for metric_normalization.enabled."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from finsight.application.ingest_document.normalize_metrics_step import NormalizeMetricsStep

from finsight.core.config.models import MetricNormalizationConfig
from finsight.domain.value_objects.reader_result import ReaderResult

pytestmark = pytest.mark.switch


@pytest.mark.switch
def test_metric_normalization_on() -> None:
    config = MetricNormalizationConfig(enabled=True)
    step = NormalizeMetricsStep.from_config(SimpleNamespace(metric_normalization=config))
    reader_result = ReaderResult(text='Revenue 10', tables=[], page_numbers=[1])

    metrics = step.run(
        reader_result=reader_result, company_id='co', period='2025', currency='USD', units='USD'
    )

    assert step.enabled is True
    assert metrics and isinstance(metrics[0], object)
    assert getattr(metrics[0], 'name', None) == 'revenue'


@pytest.mark.switch
def test_metric_normalization_off() -> None:
    config = MetricNormalizationConfig(enabled=False)
    step = NormalizeMetricsStep.from_config(SimpleNamespace(metric_normalization=config))
    raw = [{'value': '10'}]

    metrics = step.run(
        reader_result=ReaderResult(text='Revenue 10', tables=[], page_numbers=[1]),
        metrics=raw,
        company_id='co',
    )

    assert step.enabled is False
    assert metrics == raw
