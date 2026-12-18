"""Turn raw extraction evidence into metric candidates and existing entities."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from finsight.domain.entities.metric import Metric

from ._metric_fields import normalize_metric_name, normalize_period, parse_metric_number
from ._metric_table_extraction import extract_table_candidates
from ._metric_text_extraction import name_from_context

_RECORD_NAME_KEYS = ('name', 'metric_name', 'metric', 'label')


def _first_page(item: Mapping[str, Any]) -> int | None:
    pages = item.get('page_numbers')
    if isinstance(pages, Sequence) and pages:
        try:
            return int(pages[0])
        except (TypeError, ValueError):
            return None
    return None


def _record_candidate(item: Mapping[str, Any]) -> dict[str, Any] | None:
    name = next((normalize_metric_name(item.get(key)) for key in _RECORD_NAME_KEYS), None)
    value = parse_metric_number(item.get('value'))
    if name is None or value is None:
        return None
    return {
        'name': name,
        'value': value,
        'period': normalize_period(item.get('period')),
        'currency': item.get('currency'),
        'units': item.get('units') or item.get('unit'),
        'source_page': item.get('source_page') or item.get('page'),
        'source_table': item.get('source_table') or item.get('table_id'),
        'source_chunk_id': item.get('source_chunk_id') or item.get('chunk_id'),
        'caption': item.get('caption'),
    }


def extract_evidence_metrics(
    metrics: Sequence[Any] | None, *, default_page: int | None = None
) -> tuple[list[Metric], list[dict[str, Any]]]:
    """Split already-normalized entities from raw extraction evidence."""
    entities: list[Metric] = []
    candidates: list[dict[str, Any]] = []
    for item in metrics or ():
        if isinstance(item, Metric):
            entities.append(item)
            continue
        if not isinstance(item, Mapping):
            continue
        page = _first_page(item) or default_page
        figure = item.get('figure')
        if isinstance(figure, Mapping):
            candidates.extend(extract_table_candidates(figure, default_page=page))
            continue
        if item.get('rows') is not None:
            candidates.extend(extract_table_candidates({'rows': item['rows']}, default_page=page))
            continue
        record = _record_candidate(item)
        if record is not None:
            candidates.append(record)
            continue
        if item.get('context') is not None:
            name = name_from_context(str(item['context']))
            value = parse_metric_number(item.get('value'))
            if name is not None and value is not None:
                candidates.append(
                    {
                        'name': name,
                        'value': value,
                        'period': None,
                        'source_page': page,
                        'source_table': None,
                        'caption': None,
                    }
                )
    return entities, candidates
