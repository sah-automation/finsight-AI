"""Highlight derivation from signed citation locators (legacy and chunk_span)."""

from __future__ import annotations

from typing import Any

from ._step_helpers import _as_int, _get_attr, _text
from ._v1_text import (
    normalize_source_text,
    raw_offset_for_normalized,
    remap_text_offsets,
    utf16_len,
)

_REGIONS = frozenset({'header', 'row', 'note'})
_NON_TEXT_TYPES = frozenset({'table', 'tables', 'aggregate'})


def _text_highlight_dict(start: int, end: int) -> dict[str, Any]:
    return {
        'highlight_type': 'text',
        'start_char': start,
        'end_char': end,
        'table_id': None,
        'region': None,
        'row_index': None,
        'col_index': None,
    }


def _chunk_body_offset(context: Any, raw_text: str) -> int:
    """Return the raw UTF-16 offset where the chunk body starts.

    Chunk highlight spans are minted relative to the chunk body (without its
    context header). Both the stored chunk header and the displayed text must
    agree before shifting; otherwise no shift is applied.
    """
    chunk_obj = getattr(context, 'chunk_obj', None)
    header = normalize_source_text(_get_attr(chunk_obj, 'context_header', 'contextHeader'))
    if not header:
        return 0
    if not normalize_source_text(raw_text).startswith(header):
        return 0
    offset = raw_offset_for_normalized(utf16_len(header), raw_text)
    return offset if offset is not None else 0


def _cited_chunk_matches_locator(context: Any, locator: dict[str, Any]) -> bool:
    """Guard against attributing a highlight to a different chunk or type."""
    chunk_obj = getattr(context, 'chunk_obj', None)
    if chunk_obj is None or _text(locator.get('t')).lower() in _NON_TEXT_TYPES:
        return False
    if _text(getattr(context, 'content_type', '')) == 'table':
        return False
    locator_chunk = _text(locator.get('c') or locator.get('chunk_id'))
    chunk_id = _text(_get_attr(chunk_obj, 'chunk_id', 'chunk', 'id'))
    return not (locator_chunk and chunk_id and locator_chunk != chunk_id)


def build_cited_chunk_highlight(
    context: Any, locator: dict[str, Any], display_text: str
) -> dict[str, Any] | None:
    """Mark the body of the single verified cited chunk in the displayed text.

    Used when a signed chunk locator carries no explicit span (the default Ask
    citation). The chunk body is deterministic from the resolved chunk object
    and its verified context header; no arbitrary sub-span is guessed.
    """
    if not _cited_chunk_matches_locator(context, locator) or not display_text:
        return None
    header = normalize_source_text(
        _get_attr(getattr(context, 'chunk_obj', None), 'context_header', 'contextHeader')
    )
    start = utf16_len(header) if header and display_text.startswith(header) else 0
    end = utf16_len(display_text)
    if start >= end or not display_text[start:end].strip():
        return None
    return _text_highlight_dict(start, end)


def has_explicit_highlight(context: Any, locator: dict[str, Any]) -> bool:
    """Return True when the citation claims a specific span or table region."""
    existing = getattr(context, 'highlight', None)
    existing = existing if isinstance(existing, dict) else {}
    return (
        existing.get('highlight_type') == 'table'
        or existing.get('start_char') is not None
        or existing.get('end_char') is not None
        or locator.get('s') is not None
        or locator.get('e') is not None
    )


def _text_highlight(
    context: Any, locator: dict[str, Any], raw_text: str, text: str
) -> dict[str, Any] | None:
    existing = getattr(context, 'highlight', None)
    existing = existing if isinstance(existing, dict) else {}
    if existing.get('start_char') is not None or existing.get('end_char') is not None:
        raw_start = _as_int(existing.get('start_char'))
        raw_end = _as_int(existing.get('end_char'))
    else:
        raw_start = _as_int(locator.get('s'))
        raw_end = _as_int(locator.get('e'))
    if raw_start is None or raw_end is None:
        return None
    base = _chunk_body_offset(context, raw_text) if _text(locator.get('t')) == 'chunk_span' else 0
    shifted_start = raw_start + base
    shifted_end = raw_end + base
    if shifted_start < 0 or shifted_end > utf16_len(raw_text):
        return None
    remapped = remap_text_offsets(shifted_start, shifted_end, raw_text)
    if remapped is None or remapped[1] > utf16_len(text):
        return None
    return _text_highlight_dict(remapped[0], remapped[1])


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


__all__ = [
    'build_cited_chunk_highlight',
    'build_highlight',
    'has_explicit_highlight',
    'with_table_ref_offsets',
]
