"""Seam tests for converting reader output into canonical Metric entities."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from finsight.application.ingest_document.normalize_metrics_step import NormalizeMetricsStep

from finsight.domain.entities.metric import Metric
from finsight.domain.value_objects.reader_result import ReaderResult

pytestmark = pytest.mark.unit


def _reader_result() -> ReaderResult:
    return ReaderResult(
        text='',
        tables=[
            {
                'page': 2,
                'table_id': 't-1',
                'caption': 'Amounts in USD, in millions',
                'headers': ['Line item', '2025-Q1', '2025-Q2'],
                'rows': [
                    ['Revenue', '100', '120'],
                    ['Operating Expenses', '40', '50'],
                ],
            }
        ],
        page_numbers=[2],
    )


def _run_step(
    reader_result: ReaderResult,
    **overrides: object,
) -> list[Metric]:
    options: dict[str, object] = {
        'reader_result': reader_result,
        'company_id': 'co-1',
        'document_id': 'doc-1',
        'version_id': 'ver-1',
        'period': '2025',
        'currency': 'USD',
        'units': 'USD',
    }
    options.update(overrides)
    return NormalizeMetricsStep().run(**options)  # type: ignore[arg-type]


def test_table_rows_become_kpi_metrics_with_provenance() -> None:
    metrics = _run_step(_reader_result())

    assert len(metrics) == 4
    assert all(isinstance(metric, Metric) for metric in metrics)
    by_key = {(metric.name, str(metric.period)): metric for metric in metrics}
    revenue = by_key[('revenue', '2025-Q1')]
    assert revenue.value == Decimal('100')
    assert revenue.unit == 'millions'
    assert str(revenue.currency) == 'USD'
    assert str(revenue.company_id) == 'co-1'
    assert str(revenue.document_id) == 'doc-1'
    assert revenue.version_id == 'ver-1'
    assert revenue.source_page == 2
    assert revenue.source_table == 't-1'
    assert revenue.source_location == {'page': 2, 'table': 't-1'}
    assert {metric.name for metric in metrics} == {'revenue', 'operating_expenses'}


def test_regex_number_uses_nearby_name_and_document_period() -> None:
    reader_result = ReaderResult(
        text='Total Revenue: 1,234.56 for the period',
        tables=[],
        page_numbers=[3],
    )

    metrics = _run_step(reader_result, period='2025-Q4')

    assert len(metrics) == 1
    metric = metrics[0]
    assert metric.name == 'revenue'
    assert metric.value == Decimal('1234.56')
    assert metric.period == '2025-Q4'
    assert metric.source_page == 3


def test_existing_metric_entities_are_preserved() -> None:
    existing = Metric(
        metric_id='existing',
        company_id='co-1',
        name='cash',
        value=Decimal('5'),
        currency='USD',
        unit='USD',
        period='2025',
        version_id='ver-1',
    )

    metrics = _run_step(_reader_result(), metrics=[existing])

    assert existing in metrics
    assert any(metric.name == 'revenue' for metric in metrics)


def test_disabled_switch_passes_extraction_output_through_unchanged() -> None:
    raw = [{'table_index': 0, 'rows': [['Revenue', '100']]}]

    metrics = NormalizeMetricsStep(enabled=False).run(
        reader_result=_reader_result(),
        metrics=raw,
        company_id='co-1',
        document_id='doc-1',
        version_id='ver-1',
    )

    assert metrics == raw


def test_missing_company_id_fails_loudly() -> None:
    with pytest.raises(ValueError, match='company_id'):
        NormalizeMetricsStep().run(
            reader_result=_reader_result(),
            company_id='',
        )


def test_step_uses_switch_from_config() -> None:
    config = SimpleNamespace(
        metric_normalization=SimpleNamespace(enabled=False),
    )

    step = NormalizeMetricsStep.from_config(config)

    assert step.enabled is False
