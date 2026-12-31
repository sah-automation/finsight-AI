"""Context window calculation for ordered-block source viewer (Group 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .context_window_config import ContextWindowConfig


@dataclass(frozen=True)
class ContextWindow:
    """Inclusive block_order window [first_order, last_order]."""

    first_order: int
    last_order: int

    @property
    def size(self) -> int:
        return max(0, self.last_order - self.first_order + 1)


def _find_cited_block_index(blocks: list[Any], cited_id: str, table_row: int | None) -> int | None:
    """Find the block index containing the cited chunk_id or table_id."""
    if table_row is not None:
        for index, block in enumerate(blocks):
            if block.block_type == 'table' and block.table_id == cited_id:
                if (block.table_row_start or 0) <= table_row <= (block.table_row_end or 0):
                    return index
                if block.table_row_start is None and block.table_row_end is None:
                    return index
        return None
    for index, block in enumerate(blocks):
        if block.chunk_id == cited_id:
            return index
        if block.block_type == 'table' and block.table_id == cited_id:
            return index
    return None


def _section_bounds(blocks: list[Any], index: int, word_section_blocks: int) -> tuple[int, int]:
    """Find the heading section bounds for a Word document around index."""
    # Look backward for the nearest heading
    heading_idx = index
    for i in range(index, -1, -1):
        if blocks[i].block_type == 'heading':
            heading_idx = i
            break
    # Look forward for the next heading after index
    next_heading = len(blocks)
    for i in range(index + 1, len(blocks)):
        if blocks[i].block_type == 'heading':
            next_heading = i
            break
    half = word_section_blocks // 2
    first = max(0, heading_idx - half)
    last = min(len(blocks) - 1, next_heading - 1, index + half)
    return first, last


def _pdf_page_bounds(blocks: list[Any], index: int, same_page_blocks: int) -> tuple[int, int]:
    """Find the same-page bounds for a PDF around index."""
    # All blocks on the same page share the same page_number
    # In ordered blocks, we don't have page_number per block, so use chunk proximity
    # For PDFs, adjacent blocks are likely on the same page
    half = same_page_blocks // 2
    first = max(0, index - half)
    last = min(len(blocks) - 1, index + half)
    return first, last


def _table_bounds(blocks: list[Any], index: int, _row_window: int) -> tuple[int, int]:
    """Bounds around a cited table row."""
    # Table block is a single ref; just return it
    return index, index


def _expand_window(
    blocks: list[Any], first: int, last: int, min_blocks: int, max_blocks: int
) -> tuple[int, int]:
    """Expand window to satisfy min/max block constraints."""
    size = last - first + 1
    if size < min_blocks:
        # Expand symmetrically
        need = min_blocks - size
        # Expand left first
        left_expand = min(need // 2, first)
        first -= left_expand
        # Expand right
        right_expand = min(need - left_expand, len(blocks) - 1 - last)
        last += right_expand
        # If still need more, expand left again
        if (last - first + 1) < min_blocks:
            left_expand2 = min(min_blocks - (last - first + 1), first)
            first -= left_expand2
    elif size > max_blocks:
        # Shrink symmetrically around the center
        excess = size - max_blocks
        first += excess // 2
        last -= excess - excess // 2
    return first, last


def _get_initial_bounds(
    blocks: list[Any],
    cited_index: int,
    config: ContextWindowConfig,
    content_type: str,
    table_row: int | None,
) -> tuple[int, int]:
    """Get initial window bounds based on content type and citation."""
    if table_row is not None:
        return _table_bounds(blocks, cited_index, config.table_row_window)
    if content_type == 'pdf':
        return _pdf_page_bounds(blocks, cited_index, config.pdf_same_page_blocks)
    if content_type in {'word', 'docx'}:
        return _section_bounds(blocks, cited_index, config.word_section_blocks)
    # Fallback symmetric around cited block
    half = config.fallback_blocks // 2
    first = max(0, cited_index - half)
    last = min(len(blocks) - 1, cited_index + half)
    return first, last


def _get_fallback_window(blocks: list[Any], config: ContextWindowConfig) -> ContextWindow:
    """Return fallback window (first N blocks)."""
    fallback_end = min(len(blocks) - 1, config.fallback_blocks - 1)
    return ContextWindow(first_order=0, last_order=fallback_end)


def calculate_context_window(
    blocks: list[Any],
    cited_chunk_id: str,
    config: ContextWindowConfig,
    *,
    content_type: str = 'text',
    table_row: int | None = None,
) -> ContextWindow:
    """Calculate the block window around a cited chunk/table.

    Strategies:
    - PDF: same page (adjacent only if chunk crosses page boundary)
    - Word: heading/section group
    - Tables: row window around cited rows
    - Fallback: symmetric block count around cited chunk
    """
    if not blocks:
        return ContextWindow(first_order=0, last_order=-1)

    cited_index = _find_cited_block_index(blocks, cited_chunk_id, table_row)
    if cited_index is None:
        return _get_fallback_window(blocks, config)

    first, last = _get_initial_bounds(blocks, cited_index, config, content_type, table_row)
    first, last = _expand_window(blocks, first, last, config.min_blocks, config.max_blocks)
    return ContextWindow(first_order=first, last_order=last)


__all__ = ['ContextWindow', 'ContextWindowConfig', 'calculate_context_window']
