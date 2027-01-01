"""Context window config for ordered-block source viewer (Group 2)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ContextWindowConfig:
    """Config bounds for context window sizes."""

    min_blocks: int = 5
    max_blocks: int = 200
    fallback_blocks: int = 20
    pdf_same_page_blocks: int = 30
    word_section_blocks: int = 40
    table_row_window: int = 10


__all__ = ['ContextWindowConfig']
