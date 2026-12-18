"""Extract candidate metrics from reader table rows."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ._metric_fields import normalize_metric_name, normalize_period, parse_metric_number

if TYPE_CHECKING:
    from decimal import Decimal

_ROW_KEYS = ('rows', 'data', 'cells', 'table')
_HEADER_KEYS = ('headers', 'header', 'columns')
_PAGE_KEYS = ('page', 'page_number', 'source_page')
_TABLE_ID_KEYS = ('table_id', 'id')


def _rows(table: Mapping[str, Any]) -> list[Sequence[Any]]:
    for key in _ROW_KEYS:
        value = table.get(key)
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, Mapping)):
            return [
                row
                for row in value
                if isinstance(row, Sequence) and not isinstance(row, (str, bytes))
            ]
    return []


def _headers(table: Mapping[str, Any]) -> list[Any]:
    for key in _HEADER_KEYS:
        value = table.get(key)
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, Mapping)):
            return list(value)
    return []


def _source_page(table: Mapping[str, Any], default_page: int | None) -> int | None:
    for key in _PAGE_KEYS:
        value = table.get(key)
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return default_page


def _table_id(table: Mapping[str, Any]) -> str | None:
    for key in _TABLE_ID_KEYS:
        value = table.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _period_columns(headers: list[Any]) -> list[tuple[int, str]]:
    columns: list[tuple[int, str]] = []
    for index, header in enumerate(headers):
        if index == 0:
            continue
        if parse_metric_number(header) is not None:
            continue
        period = normalize_period(header)
        if period is not None:
            columns.append((index, period))
    return columns


def _row_name(row: Sequence[Any]) -> str | None:
    for cell in row:
        number = parse_metric_number(cell)
        period = normalize_period(cell)
        if number is not None or period is not None:
            continue
        name = normalize_metric_name(cell)
        if name is not None:
            return name
    return None


def _candidate(
    name: str,
    value: Any,
    period: str | None,
    *,
    page: int | None,
    table_id: str | None,
    caption: str | None,
) -> dict[str, Any]:
    return {
        'name': name,
        'value': value,
        'period': period,
        'source_page': page,
        'source_table': table_id,
        'caption': caption,
    }


def extract_table_candidates(
    table: Mapping[str, Any], *, default_page: int | None = None
) -> list[dict[str, Any]]:
    """Return named numeric candidates from one reader table."""
    rows = _rows(table)
    if not rows:
        return []
    page = _source_page(table, default_page)
    table_id = _table_id(table)
    caption = table.get('caption') or table.get('title')
    caption_text = str(caption) if caption else None
    columns = _period_columns(_headers(table))
    candidates: list[dict[str, Any]] = []
    for row in rows:
        name = _row_name(row)
        if name is None:
            continue
        candidates.extend(
            _row_candidates(row, name, columns, page=page, table_id=table_id, caption=caption_text)
        )
    return candidates


def _row_candidates(
    row: Sequence[Any],
    name: str,
    columns: list[tuple[int, str]],
    *,
    page: int | None,
    table_id: str | None,
    caption: str | None,
) -> list[dict[str, Any]]:
    if columns:
        values = [
            _candidate(name, row[index], period, page=page, table_id=table_id, caption=caption)
            for index, period in columns
            if index < len(row) and parse_metric_number(row[index]) is not None
        ]
        return values
    row_period: str | None = None
    number: Decimal | None = None
    for cell in row:
        if parse_metric_number(cell) is None and normalize_period(cell) is not None:
            row_period = normalize_period(cell)
        elif number is None and parse_metric_number(cell) is not None:
            number = parse_metric_number(cell)
    if number is None:
        return []
    return [_candidate(name, number, row_period, page=page, table_id=table_id, caption=caption)]
