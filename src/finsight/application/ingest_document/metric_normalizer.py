"""Normalize reader figures into the Metric shape consumed by KPI computation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from finsight.domain.entities.metric import Metric

from ._metric_evidence_extraction import extract_evidence_metrics
from ._metric_fields import infer_currency, infer_units, normalize_period, parse_metric_number
from ._metric_table_extraction import extract_table_candidates
from ._metric_text_extraction import extract_text_candidates


class MetricNormalizer:
    """Convert reader tables, text and raw evidence into canonical Metrics."""

    def normalize(
        self,
        reader_result: Any,
        *,
        company_id: str,
        document_id: str | None = None,
        version_id: str | None = None,
        period: str | None = None,
        currency: str | None = None,
        units: str | None = None,
        category: str | None = None,
        metrics: Sequence[Any] | None = None,
    ) -> list[Metric]:
        """Return KPI-ready Metrics, skipping figures with insufficient metadata."""
        company = str(company_id).strip() if company_id is not None else ''
        if not company:
            raise ValueError('company_id is required for metric normalization')
        document_period = normalize_period(period)
        default_page = self._default_page(reader_result)
        entities, evidence = extract_evidence_metrics(metrics, default_page=default_page)
        candidates = self._reader_candidates(reader_result, default_page) + evidence
        context = {
            'company_id': company,
            'document_id': str(document_id) if document_id is not None else None,
            'version_id': str(version_id) if version_id is not None else None,
            'period': document_period,
            'currency': str(currency).strip() if currency else None,
            'units': str(units).strip() if units else None,
            'category': str(category).strip() if category else None,
        }
        return self._dedupe(entities + self._build_metrics(candidates, context))

    @staticmethod
    def _default_page(reader_result: Any) -> int | None:
        pages = (
            reader_result.get('page_numbers')
            if isinstance(reader_result, Mapping)
            else getattr(reader_result, 'page_numbers', None)
        )
        if isinstance(pages, Sequence) and len(pages) == 1:
            try:
                return int(pages[0])
            except (TypeError, ValueError):
                return None
        return None

    @staticmethod
    def _reader_candidates(reader_result: Any, default_page: int | None) -> list[dict[str, Any]]:
        tables = (
            reader_result.get('tables')
            if isinstance(reader_result, Mapping)
            else getattr(reader_result, 'tables', None)
        )
        candidates: list[dict[str, Any]] = []
        if isinstance(tables, Sequence):
            for table in tables:
                if isinstance(table, Mapping):
                    candidates.extend(extract_table_candidates(table, default_page=default_page))
        if candidates:
            return candidates
        text = (
            reader_result.get('text')
            if isinstance(reader_result, Mapping)
            else getattr(reader_result, 'text', '')
        )
        return extract_text_candidates(str(text or ''), default_page=default_page)

    @staticmethod
    def _build_metrics(
        candidates: Sequence[dict[str, Any]], context: dict[str, Any]
    ) -> list[Metric]:
        metrics: list[Metric] = []
        for candidate in candidates:
            metric = MetricNormalizer._build_metric(candidate, context)
            if metric is not None:
                metrics.append(metric)
        return metrics

    @staticmethod
    def _build_metric(candidate: Mapping[str, Any], context: dict[str, Any]) -> Metric | None:
        value = parse_metric_number(candidate.get('value'))
        if value is None:
            return None
        caption = str(candidate.get('caption') or '')
        currency = candidate.get('currency') or infer_currency(caption) or context['currency']
        units = candidate.get('units') or infer_units(caption) or context['units']
        if not currency or not units:
            return None
        name = str(candidate.get('name') or '').strip()
        if not name:
            return None
        return Metric(
            company_id=context['company_id'],
            name=name,
            value=value,
            currency=currency,
            unit=units,
            period=normalize_period(candidate.get('period'), fallback=context['period']),
            document_id=context['document_id'],
            version_id=context['version_id'],
            category=context['category'],
            source_page=candidate.get('source_page'),
            source_table=candidate.get('source_table'),
            source_chunk_id=candidate.get('source_chunk_id'),
        )

    @staticmethod
    def _dedupe(metrics: Sequence[Metric]) -> list[Metric]:
        seen: set[tuple[Any, ...]] = set()
        unique: list[Metric] = []
        for metric in metrics:
            key = (
                metric.name,
                str(metric.value),
                str(metric.period),
                str(metric.currency),
                str(metric.unit),
                str(metric.document_id),
                str(metric.version_id),
                str(metric.source_page),
                str(metric.source_table),
            )
            if key in seen:
                continue
            seen.add(key)
            unique.append(metric)
        return unique
