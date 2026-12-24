"""Normalize raw table payloads into the source-viewer v1 table contract."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from ._step_helpers import _as_int, _get_attr, _text

if TYPE_CHECKING:
    from finsight.domain.services.table_review_policy import TableReviewPolicy

_COLUMN_TYPES = frozenset({'text', 'number', 'percent', 'currency', 'date'})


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


def _provided_column_types(raw: dict[str, Any], width: int) -> list[str] | None:
    """Return stored column types when they match the window width."""
    provided = raw.get('column_types')
    if (
        width
        and isinstance(provided, list)
        and len(provided) == width
        and all(str(item) in _COLUMN_TYPES for item in provided)
    ):
        return [str(item) for item in provided]
    return None


def _notes_from(raw: dict[str, Any]) -> list[str]:
    notes = raw.get('notes') or raw.get('footnotes') or []
    if isinstance(notes, str):
        return [notes]
    if isinstance(notes, list):
        return [_text(note) for note in notes if _text(note)]
    return []


_SHEET_KEYS = ('sheet_name', 'sheet', 'worksheet')


def _is_spreadsheet(table: Any, raw: dict[str, Any], metadata: dict[str, Any]) -> bool:
    """A sheet name exists only for spreadsheet tables."""
    if _text(raw.get('sheet_name')) or _get_attr(table, 'sheet_name', 'sheet', 'worksheet'):
        return True
    return any(_text(metadata.get(key)) for key in _SHEET_KEYS)


def _title_of(raw: dict[str, Any], metadata: dict[str, Any]) -> str | None:
    """Table title comes from the stored heading/title metadata, never invented."""
    for value in (
        raw.get('title'),
        metadata.get('title'),
        metadata.get('heading'),
        metadata.get('nearest_heading'),
        metadata.get('section'),
    ):
        text = _text(value)
        if text:
            return text
    return None


def _sheet_name_of(table: Any, raw: dict[str, Any], metadata: dict[str, Any]) -> str | None:
    if not _is_spreadsheet(table, raw, metadata):
        return None
    for value in (
        raw.get('sheet_name'),
        _get_attr(table, 'sheet_name'),
        metadata.get('sheet_name'),
        metadata.get('sheet'),
        metadata.get('worksheet'),
    ):
        text = _text(value)
        if text:
            return text
    return None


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
    review_policy: TableReviewPolicy,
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
    raw_metadata = raw.get('metadata')
    metadata: dict[str, Any] = raw_metadata if isinstance(raw_metadata, dict) else {}
    # One shared rule decides currency, units, column types and review state,
    # so ingestion and the viewer cannot disagree.
    review = review_policy.evaluate(
        {
            'headers': headers,
            'rows': all_rows,
            'units': raw.get('units'),
            'currency': raw.get('currency'),
            'column_types': _provided_column_types(raw, len(headers)),
            'needs_review': raw.get('needs_review'),
            'needs_review_reason': raw.get('needs_review_reason'),
        }
    )
    return {
        'table_id': _unique_id(_text(raw_id) or None, used_ids),
        'headers': headers,
        'rows': window,
        'column_types': review['column_types'],
        'notes': _notes_from(raw) + extracted_notes,
        'units': review['units'],
        'currency': review['currency'],
        'needs_review': bool(review['needs_review']),
        'needs_review_reason': review['needs_review_reason'],
        'row_offset': row_offset,
        'total_rows': len(all_rows),
        'rows_truncated': row_offset + len(window) < len(all_rows),
        'page_number': _as_int(_get_attr(table, 'page', 'page_number')) or page_number,
        'page_count': page_count,
        'title': _title_of(raw, metadata),
        'sheet_name': _sheet_name_of(table, raw, metadata),
    }


def normalize_tables(  # noqa: PLR0913
    raw_tables: Any,
    *,
    max_rows: int,
    review_policy: TableReviewPolicy,
    locator: dict[str, Any] | None = None,
    page_number: int | None = None,
    page_count: int | None = None,
) -> list[dict[str, Any]]:
    """Return v1 tables with unique ids, typed columns and bounded row windows."""
    if review_policy is None:
        raise ValueError('review_policy must be supplied from config')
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
            review_policy=review_policy,
        )
        for table in entries
        if table is not None
    ]


__all__ = ['normalize_tables']
