"""Legacy flattened highlight derivation (old absolute-offset tokens)."""

from __future__ import annotations

from typing import Any

from ._step_helpers import _as_int, _text
from ._v1_text import remap_text_offsets, utf16_len

_REGIONS = frozenset({'header', 'row', 'note'})


def _text_highlight(
    context: Any, locator: dict[str, Any], raw_text: str, text: str
) -> dict[str, Any] | None:
    existing = getattr(context, 'highlight', None)
    raw_start = (
        _as_int(existing.get('start_char'))
        if isinstance(existing, dict)
        else _as_int(locator.get('s'))
    )
    raw_end = (
        _as_int(existing.get('end_char'))
        if isinstance(existing, dict)
        else _as_int(locator.get('e'))
    )
    if raw_start is None or raw_end is None:
        return None
    remapped = remap_text_offsets(raw_start, raw_end, raw_text)
    if remapped is None or remapped[1] > utf16_len(text):
        return None
    return {
        'highlight_type': 'text',
        'start_char': remapped[0],
        'end_char': remapped[1],
        'table_id': None,
        'region': None,
        'row_index': None,
        'col_index': None,
    }


def _region_indices(
    locator: dict[str, Any], table: dict[str, Any], region: str
) -> tuple[int | None, int | None] | None:
    cited_row = _as_int(locator.get('ri') or locator.get('row_index'))
    col_index = _as_int(locator.get('ci') or locator.get('col_index'))
    if _text(locator.get('t')) == 'table':
        cited_row = _as_int(locator.get('s'))
        col_index = _as_int(locator.get('e'))
    if region == 'note':
        return (None, None) if table['notes'] else None
    if region == 'header':
        if not table['headers']:
            return None
        row_index = None
    else:
        if cited_row is None or cited_row < table['row_offset']:
            return None
        row_index = cited_row - table['row_offset']
        if row_index >= len(table['rows']):
            return None
    if col_index is not None and col_index >= len(table['headers']):
        return None
    return row_index, col_index


def _table_highlight(
    locator: dict[str, Any], tables: list[dict[str, Any]]
) -> dict[str, Any] | None:
    table_id = _text(locator.get('tid') or locator.get('table_id') or locator.get('c')) or (
        tables[0]['table_id'] if tables else None
    )
    table = next((item for item in tables if item['table_id'] == table_id), None)
    region = _text(locator.get('region') or locator.get('r')) or 'row'
    if table is None or region not in _REGIONS:
        return None
    indices = _region_indices(locator, table, region)
    if indices is None:
        return None
    row_index, col_index = indices
    return {
        'highlight_type': 'table',
        'start_char': None,
        'end_char': None,
        'table_id': table['table_id'],
        'region': region,
        'row_index': row_index,
        'col_index': col_index,
    }


def with_table_ref_offsets(
    highlight: dict[str, Any] | None, blocks: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Set zero-length table highlight offsets to the table's ref position."""
    if highlight is None or highlight.get('highlight_type') != 'table':
        return highlight
    ref = next(
        (
            block
            for block in blocks
            if block.get('block_type') == 'table'
            and block.get('table_id') == highlight.get('table_id')
        ),
        None,
    )
    if ref is None:
        return None
    return {**highlight, 'start_char': ref['start_char'], 'end_char': ref['end_char']}


def build_highlight(
    context: Any, raw_text: str, text: str, tables: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Return a contract-valid highlight or ``None`` when nothing can be cited."""
    locator = _locator(context)
    existing = getattr(context, 'highlight', None)
    existing = existing if isinstance(existing, dict) else {}
    is_table = (
        existing.get('highlight_type') == 'table'
        or _text(locator.get('t')) in {'table', 'tables'}
        or bool(tables and not text.strip())
    )
    if is_table:
        return _table_highlight({**locator, **existing}, tables)
    return _text_highlight(context, locator, raw_text, text)


def _locator(context: Any) -> dict[str, Any]:
    payload = getattr(context, 'locator_payload', None)
    return payload if isinstance(payload, dict) else {}


__all__ = ['build_highlight', 'with_table_ref_offsets']
