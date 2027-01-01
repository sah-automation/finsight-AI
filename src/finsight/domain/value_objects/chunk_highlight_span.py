"""Relative UTF-16 highlight span inside a chunk body (Group 2)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkHighlightSpan:
    """A cited span expressed in UTF-16 offsets relative to the chunk body."""

    chunk_id: str
    start_char: int
    end_char: int

    def __post_init__(self) -> None:
        if self.start_char < 0 or self.end_char < self.start_char:
            raise ValueError('chunk highlight span requires 0 <= start_char <= end_char')


__all__ = ['ChunkHighlightSpan']
