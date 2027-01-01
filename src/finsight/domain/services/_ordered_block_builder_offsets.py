"""Offset and position helpers for OrderedBlockBuilder."""

from __future__ import annotations

from typing import Any

_MAX_HEADING_LEVEL = 3


def utf16_len(value: str) -> int:
    """Length in UTF-16 code units (browser string offsets)."""
    return len(value.encode('utf-16-le')) // 2


def utf16_offset(value: str, char_index: int) -> int:
    """UTF-16 offset of a Python character index inside ``value``."""
    return utf16_len(value[:char_index])


def _locate_sequential(
    haystack: str, needles: list[str | None], label: str
) -> list[tuple[int, int] | None]:
    cursor = 0
    ranges: list[tuple[int, int] | None] = []
    for needle in needles:
        if needle is None:
            ranges.append(None)
            continue
        found = haystack.find(needle, cursor)
        if found < 0:
            raise ValueError(f'{label} is not present in the reader text in order')
        end = found + len(needle)
        ranges.append((found, end))
        cursor = end
    return ranges


def locate_flat_ranges(text: str, items: list[dict[str, Any]]) -> list[tuple[int, int] | None]:
    """Locate each stream item's exact ``flat_text`` inside ``ReaderResult.text``.

    Table refs whose ``flat_text`` is absent still get a zero-length viewer
    offset, but no chunk-body mapping; readers that cannot place a table inside
    flattened text never guess its position.
    """
    needles: list[str | None] = []
    for item in items:
        flat = item.get('flat_text')
        if flat is None and item.get('kind') == 'table':
            needles.append(None)
        else:
            if not flat:
                raise ValueError('ordered stream text item requires flat_text')
            needles.append(str(flat))
    if not any(needles):
        return [None] * len(items)
    ranges = _locate_sequential(text, needles, 'ordered stream item')
    located: list[tuple[int, int] | None] = []
    for found in ranges:
        located.append(
            (utf16_offset(text, found[0]), utf16_offset(text, found[1]))
            if found is not None
            else None
        )
    return located


def locate_chunk_ranges(text: str, chunks: list[Any]) -> list[tuple[int, int]]:
    """Locate every chunk body inside ``ReaderResult.text`` in ordinal order."""
    ordered = sorted(chunks, key=lambda chunk: int(getattr(chunk, 'ordinal', 0)))
    ranges = _locate_sequential(
        text, [str(getattr(chunk, 'text', '')) for chunk in ordered], 'chunk body'
    )
    return [
        (utf16_offset(text, start), utf16_offset(text, end))
        for found in ranges
        if found is not None
        for start, end in [found]
    ]


def heading_level_from_style(item: dict[str, Any]) -> int | None:
    """Map Word/Textract style names or outline levels to closed levels 1..3."""
    explicit = item.get('heading_level')
    if explicit is not None:
        return max(1, min(_MAX_HEADING_LEVEL, int(explicit)))
    outline = item.get('outline_level')
    if outline is not None:
        return max(1, min(_MAX_HEADING_LEVEL, int(outline) + 1))
    style = str(item.get('style') or '').strip().lower()
    if style in {'title', 'subtitle'}:
        return 1
    if style.startswith('heading'):
        tail = style[len('heading') :].strip()
        if not tail:
            return 1
        try:
            return max(1, min(_MAX_HEADING_LEVEL, int(tail)))
        except ValueError:
            return 1
    return None


def assign_viewer_offsets(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign UTF-16 viewer offsets, with zero-length table refs at the next text start."""
    positioned, total_text_len = _position_text_items(items)
    return _finalize_table_offsets(positioned, total_text_len)


def _position_text_items(
    items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    positioned: list[dict[str, Any]] = []
    cursor = 0
    current_heading: str | None = None
    for item in items:
        entry = dict(item)
        if item.get('kind') == 'table':
            entry['start_char'] = None
            entry['end_char'] = None
            entry['section_heading'] = current_heading
            positioned.append(entry)
            continue
        text = str(item.get('text') or '')
        entry['start_char'] = cursor
        entry['end_char'] = cursor + utf16_len(text)
        if item.get('kind') == 'heading':
            current_heading = text.strip() or current_heading
        entry['section_heading'] = current_heading
        cursor = entry['end_char'] + 1
        positioned.append(entry)
    return positioned, max(0, cursor - 1)


def _finalize_table_offsets(
    positioned: list[dict[str, Any]], total_text_len: int
) -> list[dict[str, Any]]:
    next_text_start: int | None = None
    for entry in reversed(positioned):
        if entry.get('kind') == 'table':
            entry['start_char'] = next_text_start if next_text_start is not None else total_text_len
            entry['end_char'] = entry['start_char']
        else:
            next_text_start = entry['start_char']
    return positioned
