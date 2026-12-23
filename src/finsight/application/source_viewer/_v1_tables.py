"""Normalize raw table payloads into the source-viewer v1 table contract."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from ._step_helpers import _as_int, _get_attr, _text

_COLUMN_TYPES = frozenset({'text', 'number', 'percent', 'currency', 'date'})
_REVIEW_REASONS = frozenset(
    {'units_missing', 'currency_missing', 'low_confidence', 'table_ambiguous'}
)
_CURRENCY_MARKS = ('$', '€', '£', '₹', '¥')
_ISO_DATE_MIN_LEN = 10


def _format_cell(value: Any) -> str:
    """Format a cell without float rounding or scientific notation."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, float):
        return format(Decimal(str(value)), 'f')
    return _text(value)


def _decimal_of(value: str) -> Decimal | None:
    cleaned = value.strip().replace(',', '')
    for mark in _CURRENCY_MARKS:
        cleaned = cleaned.replace(mark, '')
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _infer_column_type(values: list[str], currency: str | None) -> str:
    filled = [value.strip() for value in values if value.strip()]
    if not filled:
        return 'text'
    if all(value.endswith('%') and _decimal_of(value[:-1]) is not None for value in filled):
        return 'percent'
    if currency or any(any(mark in value for mark in _CURRENCY_MARKS) for value in filled):
        return 'currency'
    if all(_decimal_of(value) is not None for value in filled):
        return 'number'
    if all(
        len(value) >= _ISO_DATE_MIN_LEN and value[4:5] == '-' and value[7:8] == '-'
        for value in filled
    ):
        return 'date'
    return 'text'


def _raw_payload(table: Any) -> dict[str, Any]:
    if isinstance(table, dict):
        for key in ('payload', 'data', 'structured', 'json', 'table_data'):
            nested = table.get(key)
            if isinstance(nested, dict):
                return nested
        return table
    for key in ('payload', 'data', 'structured', 'json', 'table_data'):
        nested = _get_attr(table, key)
        if isinstance(nested, dict):
            return nested
    return {}


def _headers_from(raw: dict[str, Any], first_row: Any) -> list[str]:
    headers = raw.get('headers') or raw.get('columns')
    if isinstance(headers, list) and headers:
        return [_text(header) for header in headers]
    if isinstance(first_row, dict):
        return [str(key) for key in first_row]
    return []


def _rows_from(raw: dict[str, Any], headers: list[str]) -> tuple[list[list[str]], list[str]]:
    raw_rows = raw.get('rows') or []
    rows: list[list[str]] = []
    note_rows: list[str] = []
    width = len(headers)
    for row in raw_rows:
        if isinstance(row, dict):
            rows.append([_format_cell(row.get(header)) for header in headers])
        elif isinstance(row, (list, tuple)):
            cells = [_format_cell(cell) for cell in row]
            if width and len(cells) > width:
                cells = cells[:width]
            if width and len(cells) < width:
                non_empty = [cell for cell in cells if cell.strip()]
                # A single-cell note/footnote row (e.g. "Note: ...") should render
                # full-width. Move it to notes so data rows stay rectangular (the v1
                # contract requires every row to match header width) and the frontend
                # renders notes with colspan.
                if len(non_empty) == 1:
                    note_rows.append(non_empty[0])
                    continue
                cells.extend([''] * (width - len(cells)))
            rows.append(cells)
    return rows, note_rows


def _column_types_from(
    raw: dict[str, Any], rows: list[list[str]], currency: str | None
) -> list[str]:
    provided = raw.get('column_types')
    width = len(rows[0]) if rows else 0
    if (
        width
        and isinstance(provided, list)
        and len(provided) == width
        and all(str(item) in _COLUMN_TYPES for item in provided)
    ):
        return [str(item) for item in provided]
    return [
        _infer_column_type([row[index] if index < len(row) else '' for row in rows], currency)
        for index in range(len(rows[0]) if rows else 0)
    ]


def _notes_from(raw: dict[str, Any]) -> list[str]:
    notes = raw.get('notes') or raw.get('footnotes') or []
    if isinstance(notes, str):
        return [notes]
    if isinstance(notes, list):
        return [_text(note) for note in notes if _text(note)]
    return []


def _review_status(
    raw: dict[str, Any], column_types: list[str], units: str | None, currency: str | None
) -> tuple[bool, str | None]:
    reason: str | None = None
    if 'number' in column_types and units is None:
        reason = 'units_missing'
    elif 'currency' in column_types and currency is None:
        reason = 'currency_missing'
    if reason is None:
        raw_reason = raw.get('needs_review_reason')
        if raw_reason is not None and str(raw_reason) in _REVIEW_REASONS:
            reason = str(raw_reason)
    return bool(raw.get('needs_review')) or reason is not None, reason


def _window_rows(
    rows: list[list[str]], max_rows: int, locator: dict[str, Any]
) -> tuple[list[list[str]], int]:
    offset = _as_int(locator.get('row_offset') or locator.get('ro')) or 0
    cited = _as_int(locator.get('row_index') or locator.get('ri'))
    if _text(locator.get('t')) == 'table':
        cited = _as_int(locator.get('s'))
    if (
        cited is not None
        and 0 <= cited < len(rows)
        and (cited < offset or cited >= offset + max_rows)
    ):
        offset = max(0, min(cited - max_rows // 2, max(0, len(rows) - 1)))
    offset = max(0, min(offset, max(0, len(rows) - 1)))
    return rows[offset : offset + max_rows], offset


def _unique_id(raw_id: str | None, used: set[str]) -> str:
    base = raw_id or f'table-{len(used) + 1}'
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f'{base}-{suffix}'
        suffix += 1
    used.add(candidate)
    return candidate


def _one_table(  # noqa: PLR0913
    table: Any,
    *,
    locator: dict[str, Any],
    max_rows: int,
    used_ids: set[str],
    page_number: int | None,
    page_count: int | None,
) -> dict[str, Any]:
    raw = _raw_payload(table)
    headers = _headers_from(raw, raw.get('rows', [None])[0] if raw.get('rows') else None)
    if not headers and isinstance(raw.get('rows'), list) and raw['rows']:
        headers = [f'Column {i + 1}' for i in range(len(raw['rows'][0]))]
    all_rows, extracted_notes = _rows_from(raw, headers)
    # Some DOCX/HTML extractors repeat the header as the first body row.
    if (
        all_rows
        and headers
        and [cell.strip() for cell in all_rows[0]] == [str(header).strip() for header in headers]
    ):
        all_rows = all_rows[1:]
    window, row_offset = _window_rows(all_rows, max_rows, locator)
    raw_id = _get_attr(table, 'table_id', 'id') or raw.get('table_id') or raw.get('id')
    units = _text(raw.get('units')) or None
    currency = _text(raw.get('currency')) or None
    column_types = _column_types_from(raw, all_rows, currency)
    needs_review, reason = _review_status(raw, column_types, units, currency)
    raw_metadata = raw.get('metadata')
    metadata: dict[str, Any] = raw_metadata if isinstance(raw_metadata, dict) else {}
    label = (
        raw.get('sheet_name')
        or _get_attr(table, 'sheet_name')
        or metadata.get('sheet_name')
        or metadata.get('title')
    )
    return {
        'table_id': _unique_id(_text(raw_id) or None, used_ids),
        'headers': headers,
        'rows': window,
        'column_types': column_types,
        'notes': _notes_from(raw) + extracted_notes,
        'units': units,
        'currency': currency,
        'needs_review': needs_review,
        'needs_review_reason': reason,
        'row_offset': row_offset,
        'total_rows': len(all_rows),
        'rows_truncated': row_offset + len(window) < len(all_rows),
        'page_number': _as_int(_get_attr(table, 'page', 'page_number')) or page_number,
        'page_count': page_count,
        'sheet_name': _text(label) or None,
    }


def normalize_tables(
    raw_tables: Any,
    *,
    max_rows: int,
    locator: dict[str, Any] | None = None,
    page_number: int | None = None,
    page_count: int | None = None,
) -> list[dict[str, Any]]:
    """Return v1 tables with unique ids, typed columns and bounded row windows."""
    entries = raw_tables if isinstance(raw_tables, list) else list(raw_tables or [])
    used_ids: set[str] = set()
    return [
        _one_table(
            table,
            locator=locator or {},
            max_rows=max_rows,
            used_ids=used_ids,
            page_number=page_number,
            page_count=page_count,
        )
        for table in entries
        if table is not None
    ]


__all__ = ['normalize_tables']
