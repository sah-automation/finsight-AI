"""UTF-16 offset helpers for the source-viewer v1 contract."""

from __future__ import annotations

from typing import Any

from ._step_helpers import _text

_UTF16_MAX_CODE_POINT = 0xFFFF


def utf16_len(value: str) -> int:
    """Length in UTF-16 code units (matches browser string offsets)."""
    return len(value.encode('utf-16-le')) // 2


def normalize_source_text(value: Any) -> str:
    """Normalize line endings to ``\\n`` without trimming."""
    return _text(value).replace('\r\n', '\n').replace('\r', '\n')


def utf16_offset_map(raw: str) -> list[int]:
    """Map each raw code-point boundary to its UTF-16 offset in normalized text.

    ``\\r\\n`` collapses to a single ``\\n``: the boundary between ``\\r`` and
    ``\\n`` maps to the same offset as the boundary before ``\\r``.
    """
    offsets = [0] * (len(raw) + 1)
    current = 0
    for index, char in enumerate(raw):
        offsets[index] = current
        if char == '\r':
            if index + 1 < len(raw) and raw[index + 1] == '\n':
                continue
            current += 1
        else:
            current += 2 if ord(char) > _UTF16_MAX_CODE_POINT else 1
    offsets[len(raw)] = current
    return offsets


def remap_text_offsets(start: int, end: int, raw_text: str) -> tuple[int, int] | None:
    """Remap raw code-point offsets to normalized UTF-16 offsets."""
    if start < 0 or end <= start or end > len(raw_text):
        return None
    offsets = utf16_offset_map(raw_text)
    normalized_start = offsets[start]
    normalized_end = offsets[end]
    if normalized_end <= normalized_start:
        normalized_end = min(utf16_len(normalize_source_text(raw_text)), normalized_start + 1)
    return normalized_start, normalized_end
