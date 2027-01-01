"""Validate ordered source-viewer block offsets.

Viewer text is all text blocks (paragraphs and headings) joined with ``\\n``;
table refs add no characters or separator, so a ref sits at the start offset of
the next text block (or at the end of text). A context window may start above 0.
"""

from __future__ import annotations

from typing import Any

_TEXT_TYPES = frozenset({'paragraph', 'heading'})


def utf16_len(value: str) -> int:
    """Length in UTF-16 code units (matches browser string offsets)."""
    return len(value.encode('utf-16-le')) // 2


def _text_block_ranges(
    text_blocks: list[tuple[int, Any]],
) -> tuple[list[tuple[int, int]], dict[int, int], int]:
    text_ranges: list[tuple[int, int]] = []
    starts: dict[int, int] = {}
    cursor = text_blocks[0][1].start_char if text_blocks else 0
    if cursor < 0:
        raise ValueError('block offsets must be non-negative')
    for index, block in text_blocks:
        if block.start_char != cursor:
            raise ValueError('blocks must be ordered without overlaps')
        end = cursor + utf16_len(block.text)
        if block.end_char != end:
            raise ValueError('paragraph/heading offsets must match UTF-16 text length')
        starts[index] = cursor
        text_ranges.append((cursor, end))
        cursor = end + 1  # '\n' separator before the next text block
    return text_ranges, starts, cursor - 1 if text_blocks else 0


def block_offset_maps(blocks: list[Any]) -> tuple[list[tuple[int, int]], dict[str, int]]:
    """Return text block ranges and table ref positions, or raise on invalid order."""
    text_blocks = [
        (index, block)
        for index, block in enumerate(blocks)
        if getattr(block, 'block_type', None) in _TEXT_TYPES
    ]
    text_ranges, starts, end_of_text = _text_block_ranges(text_blocks)
    text_indices = list(starts)
    table_refs: dict[str, int] = {}
    for index, item in enumerate(blocks):
        if getattr(item, 'block_type', None) != 'table':
            continue
        expected = next((starts[j] for j in text_indices if j > index), end_of_text)
        if item.start_char != expected or item.end_char != expected:
            raise ValueError('table ref must be zero-length at its stream position')
        table_refs[item.table_id] = expected
    return text_ranges, table_refs


__all__ = ['block_offset_maps', 'utf16_len']
