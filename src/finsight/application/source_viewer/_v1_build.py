"""Assemble the v1 block stream, table windows and highlight."""

from __future__ import annotations

from typing import Any

from ._step_helpers import _as_int, _text
from ._v1_tables import normalize_tables
from ._v1_text import normalize_source_text, remap_text_offsets, utf16_len

_REGIONS = frozenset({'header', 'row', 'note'})
_MIN_CELL_RUN_LINES = 3
_MIN_CELL_RUN_CELLS = 4


def _locator(context: Any) -> dict[str, Any]:
    payload = getattr(context, 'locator_payload', None)
    return payload if isinstance(payload, dict) else {}


def _line_key(value: str) -> str:
    """Whitespace-normalized line, so tab- and space-separated rows both match."""
    return ' '.join(value.split())


def _table_line_set(tables: list[dict[str, Any]]) -> set[str]:
    """Lines that are table content rendered separately as structured tables."""
    lines: set[str] = set()
    for table in tables:
        groups = [table.get('headers') or []]
        groups.extend(row for row in (table.get('rows') or []) if isinstance(row, list))
        for cells in groups:
            if not cells:
                continue
            lines.add(_line_key('\t'.join(str(c) for c in cells)))
            lines.add(_line_key(' '.join(str(c) for c in cells)))
        for note in table.get('notes') or []:
            note_text = _line_key(str(note))
            if note_text:
                lines.add(note_text)
    lines.discard('')
    return lines


def _table_cell_sequence(tables: list[dict[str, Any]]) -> list[str]:
    """Flattened non-empty cells of every rendered table, in display order."""
    cells: list[str] = []
    for table in tables:
        for group in [table.get('headers') or [], *(table.get('rows') or [])]:
            if isinstance(group, list):
                cells.extend(_line_key(str(c)) for c in group if _line_key(str(c)))
    return cells


def _cell_run_span(lines: list[str], expected: list[str], start: int) -> int | None:
    """Return the end line index of a contiguous run matching ``expected`` cells.

    Scanned PDFs often emit one cell per line; each source line may also carry a
    run of consecutive cells (e.g. a summary row). Only an exact ordered match of
    the entire table cell sequence is accepted, so prose is never removed.
    """
    pos = start
    index = 0
    while pos < len(lines) and index < len(expected):
        key = _line_key(lines[pos])
        if not key:
            pos += 1
            continue
        if key == expected[index]:
            index += 1
            pos += 1
            continue
        probe = ''
        consumed = 0
        for next_index in range(index, len(expected)):
            probe = (probe + ' ' + expected[next_index]).strip()
            if key == probe:
                consumed = next_index - index + 1
                index = next_index + 1
                pos += 1
                break
        if not consumed:
            return None
    return pos if index == len(expected) and pos - start >= _MIN_CELL_RUN_LINES else None


def _cell_run_lines(text: str, tables: list[dict[str, Any]]) -> set[int]:
    """Line indices belonging to a cell-per-line rendering of a whole table."""
    expected = _table_cell_sequence(tables)
    if len(expected) < _MIN_CELL_RUN_CELLS:
        return set()
    lines = text.split('\n')
    for start, line in enumerate(lines):
        if _line_key(line) == expected[0]:
            end = _cell_run_span(lines, expected, start)
            if end is not None:
                return set(range(start, end))
    return set()


def _strip_table_lines(text: str, tables: list[dict[str, Any]]) -> str:
    """Remove lines duplicated by structured tables, keep surrounding prose.

    Source chunks often contain the full sheet/document text (including every
    table row) while the same rows are also emitted as structured table blocks.
    Showing both duplicates content. We only drop lines that exactly match a
    rendered table row/header/note; unmatched lines (headings, prose, context)
    are preserved so surrounding meaning is not lost.
    """
    if not text or not tables:
        return text
    table_lines = _table_line_set(tables)
    if not table_lines:
        return text
    cell_run = _cell_run_lines(text, tables)
    kept: list[str] = []
    for line_index, line in enumerate(text.split('\n')):
        stripped = line.strip()
        if not stripped:
            if kept and kept[-1] != '':
                kept.append('')
            continue
        if line_index in cell_run or _line_key(stripped) in table_lines:
            continue
        kept.append(line)
    while kept and kept[-1] == '':
        kept.pop()
    return '\n'.join(kept).strip()


def _paragraph_block(text: str) -> dict[str, Any]:
    return {
        'block_type': 'paragraph',
        'text': text,
        'start_char': 0,
        'end_char': utf16_len(text),
    }


def build_blocks(
    text: str,
    tables: list[dict[str, Any]],
    *,
    has_text_highlight: bool = False,
) -> list[dict[str, Any]]:
    """Paragraph plus one reference per table, without duplicating table rows.

    Stripping is skipped when a text highlight is active because its offsets are
    absolute over the original normalized text (table highlights are unaffected).
    """
    display_text = text
    if tables and not has_text_highlight:
        display_text = _strip_table_lines(text, tables)
    blocks = []
    # Keep an explicit (possibly empty) paragraph for text-only sources.
    if display_text or not tables:
        blocks.append(_paragraph_block(display_text))
    blocks.extend(
        {'block_type': 'table', 'table_id': table['table_id'], 'start_char': None, 'end_char': None}
        for table in tables
    )
    return blocks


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


def build_v1_content(
    context: Any,
    *,
    max_rows: int,
    review_policy: Any,
    page_number: int | None,
    page_count: int | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    """Build the normalized blocks, windowed tables and highlight together."""
    raw_text = _text(context.text)
    text = normalize_source_text(raw_text)
    tables = normalize_tables(
        context.tables,
        max_rows=max_rows,
        review_policy=review_policy,
        locator=_locator(context),
        page_number=page_number,
        page_count=page_count,
    )
    highlight = build_highlight(context, raw_text, text, tables)
    blocks = build_blocks(
        text,
        tables,
        has_text_highlight=bool(highlight and highlight.get('highlight_type') == 'text'),
    )
    return blocks, tables, highlight


__all__ = ['build_blocks', 'build_highlight', 'build_v1_content']
