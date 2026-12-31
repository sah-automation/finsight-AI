"""Context window calculation for ordered-block source viewer (Group 2)."""

from __future__ import annotations

from dataclasses import dataclass

from finsight.application.source_viewer.context_window import (
    ContextWindowConfig,
    calculate_context_window,
)


@dataclass
class _Block:
    block_order: int
    block_type: str
    chunk_id: str | None = None
    table_id: str | None = None
    table_row_start: int | None = None
    table_row_end: int | None = None


class TestContextWindowCalculation:
    def test_fallback_when_no_cited_chunk_found(self) -> None:
        blocks = [
            _Block(block_order=i, block_type='paragraph', chunk_id=f'c{i}') for i in range(25)
        ]
        cited_chunk_id = 'not-found'
        cfg = ContextWindowConfig(min_blocks=5, max_blocks=200, fallback_blocks=20)
        window = calculate_context_window(blocks, cited_chunk_id, cfg)
        assert window.first_order == 0
        assert window.last_order == 19  # 20 blocks (fallback)

    def test_pdf_same_page_uses_adjacent_only_if_chunk_crosses_page(self) -> None:
        blocks = [
            _Block(block_order=0, block_type='paragraph', chunk_id='c1'),
            _Block(block_order=1, block_type='paragraph', chunk_id='c1'),
            _Block(block_order=2, block_type='paragraph', chunk_id='c2'),
            _Block(block_order=3, block_type='paragraph', chunk_id='c2'),
        ]
        cfg = ContextWindowConfig(
            min_blocks=5, max_blocks=200, fallback_blocks=20, pdf_same_page_blocks=30
        )
        window = calculate_context_window(blocks, 'c2', cfg, content_type='pdf')
        # c2 starts at block_order 2, window should include around it
        assert window.first_order <= 2
        assert window.last_order >= 3

    def test_word_section_groups_by_heading(self) -> None:
        # Word documents with heading blocks
        blocks = [
            _Block(block_order=0, block_type='heading', chunk_id='c1'),
            _Block(block_order=1, block_type='paragraph', chunk_id='c1'),
            _Block(block_order=2, block_type='paragraph', chunk_id='c2'),
            _Block(block_order=3, block_type='heading', chunk_id='c3'),
            _Block(block_order=4, block_type='paragraph', chunk_id='c3'),
        ]
        cfg = ContextWindowConfig(
            min_blocks=5, max_blocks=200, fallback_blocks=20, word_section_blocks=40
        )
        window = calculate_context_window(blocks, 'c2', cfg, content_type='word')
        assert window.first_order <= 2
        assert window.last_order >= 2

    def test_table_window_around_cited_rows(self) -> None:
        blocks = [
            _Block(block_order=0, block_type='paragraph', chunk_id='c1'),
            _Block(
                block_order=1,
                block_type='table',
                chunk_id=None,
                table_id='t1',
                table_row_start=0,
                table_row_end=4,
            ),
            _Block(block_order=2, block_type='paragraph', chunk_id='c2'),
        ]
        cfg = ContextWindowConfig(
            min_blocks=2, max_blocks=200, fallback_blocks=20, table_row_window=10
        )
        window = calculate_context_window(blocks, 't1', cfg, table_row=2)
        assert window.first_order <= 1
        assert window.last_order >= 1

    def test_min_blocks_enforced(self) -> None:
        blocks = [
            _Block(block_order=i, block_type='paragraph', chunk_id=f'c{i}') for i in range(10)
        ]
        cfg = ContextWindowConfig(min_blocks=5, max_blocks=200, fallback_blocks=20)
        window = calculate_context_window(blocks, 'c3', cfg)
        assert window.last_order - window.first_order + 1 >= cfg.min_blocks

    def test_max_blocks_enforced(self) -> None:
        blocks = [
            _Block(block_order=i, block_type='paragraph', chunk_id=f'c{i}') for i in range(500)
        ]
        cfg = ContextWindowConfig(min_blocks=5, max_blocks=20, fallback_blocks=20)
        window = calculate_context_window(blocks, 'c100', cfg)
        assert window.last_order - window.first_order + 1 <= cfg.max_blocks
