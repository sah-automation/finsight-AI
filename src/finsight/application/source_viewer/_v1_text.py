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


def utf16_offset_map(raw: str) -> list[int | None]:
    """Map raw UTF-16 code-unit boundaries to normalized UTF-16 offsets.

    ``None`` marks boundaries inside a surrogate pair. ``\\r\\n`` collapses to a
    single ``\\n``: the boundary between ``\\r`` and ``\\n`` maps to the same
    offset as the boundary before ``\\r``.
    """
    offsets: list[int | None] = [None] * (utf16_len(raw) + 1)
    offsets[0] = 0
    current = 0
    position = 0
    for index, char in enumerate(raw):
        if char == '\r' and index + 1 < len(raw) and raw[index + 1] == '\n':
            offsets[position + 1] = current
            position += 1
            continue
        width = 2 if ord(char) > _UTF16_MAX_CODE_POINT else 1
        if width > 1:
            position += 2
        else:
            position += 1
        current += width
        offsets[position] = current
    return offsets


def raw_offset_for_normalized(offset: int, raw_text: str) -> int | None:
    """Return the largest raw UTF-16 boundary mapping to ``offset``.

    ``\\r\\n`` collapses to one ``\\n``, so two raw boundaries map to the same
    normalized offset. Choosing the largest skips the whole line ending.
    ``None`` means the normalized offset is not a raw boundary.
    """
    if offset < 0:
        return None
    offsets = utf16_offset_map(raw_text)
    for raw_position in range(len(offsets) - 1, -1, -1):
        if offsets[raw_position] == offset:
            return raw_position
    return None


def remap_text_offsets(start: int, end: int, raw_text: str) -> tuple[int, int] | None:
    """Remap raw UTF-16 offsets to normalized UTF-16 offsets."""
    offsets = utf16_offset_map(raw_text)
    if start < 0 or end <= start or end > len(offsets) - 1:
        return None
    normalized_start = offsets[start]
    normalized_end = offsets[end]
    if normalized_start is None or normalized_end is None:
        return None
    if normalized_end <= normalized_start:
        normalized_end = min(utf16_len(normalize_source_text(raw_text)), normalized_start + 1)
    return normalized_start, normalized_end
