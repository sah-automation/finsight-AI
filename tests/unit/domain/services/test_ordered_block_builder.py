"""Ordered-block builder domain tests (release 1 of Group 2)."""

from __future__ import annotations

from typing import Any

from finsight.core.types import CompanyId
from finsight.domain.entities.chunk import Chunk
from finsight.domain.services.ordered_block_builder import OrderedBlockBuilder
from finsight.domain.value_objects.reader_result import ReaderResult
from finsight.domain.value_objects.word_heading_rule import WordHeadingRule

COMPANY = CompanyId('company-a')


def _chunk(text: str, ordinal: int = 0) -> Chunk:
    return Chunk.create(
        company_id=COMPANY,
        document_id='document-a',
        version_id='version-1',
        text=text,
        ordinal=ordinal,
    )


def _stream_item(kind: str, **kwargs: Any) -> dict[str, Any]:
    return {'kind': kind, **kwargs}


class TestOrderedBlockBuilder:
    def test_text_table_text_offsets_and_zero_length_table_ref(self) -> None:
        flat = '1. Terms\nPayment in 30 days.\nProduct\tUnit price (USD)\nWidget\t10 USD\n2. Pricing\nNet 15.'
        result = ReaderResult(
            text=flat,
            tables=[
                {
                    'table_id': 'table-1',
                    'headers': ['Product', 'Unit price (USD)'],
                    'rows': [['Product', 'Unit price (USD)'], ['Widget', '10 USD']],
                }
            ],
            ordered_stream=[
                _stream_item('heading', text='1. Terms', style='Heading 1', flat_text='1. Terms'),
                _stream_item(
                    'paragraph', text='Payment in 30 days.', flat_text='Payment in 30 days.'
                ),
                _stream_item(
                    'table',
                    table_id='table-1',
                    row_start=0,
                    row_end=1,
                    flat_text='Product\tUnit price (USD)\nWidget\t10 USD',
                ),
                _stream_item(
                    'heading', text='2. Pricing', style='Heading 1', flat_text='2. Pricing'
                ),
                _stream_item('paragraph', text='Net 15.', flat_text='Net 15.'),
            ],
        )

        blocks = OrderedBlockBuilder().build(result, [], company_id=COMPANY, version_id='version-1')

        viewer_text = '\n'.join(block.text or '' for block in blocks if block.block_type != 'table')
        assert viewer_text == '1. Terms\nPayment in 30 days.\n2. Pricing\nNet 15.'
        assert [block.block_type for block in blocks] == [
            'heading',
            'paragraph',
            'table',
            'heading',
            'paragraph',
        ]
        assert [block.heading_level for block in blocks] == [1, None, None, 1, None]
        assert [(block.start_char, block.end_char) for block in blocks] == [
            (0, 8),
            (9, 28),
            (29, 29),
            (29, 39),
            (40, 47),
        ]
        assert blocks[2].table_id == 'table-1'
        assert (blocks[2].table_row_start, blocks[2].table_row_end) == (0, 1)
        assert blocks[3].section_heading == '2. Pricing'

    def test_chunk_body_offsets_and_first_last_block_order(self) -> None:
        flat = 'Terms apply.\nProduct\tUnit price (USD)\nWidget\t10 USD\nNet 15 days.'
        chunk_text = 'Terms apply.\nProduct\tUnit price (USD)\nWidget\t10 USD'
        result = ReaderResult(
            text=flat,
            ordered_stream=[
                _stream_item('paragraph', text='Terms apply.', flat_text='Terms apply.'),
                _stream_item(
                    'table',
                    table_id='table-1',
                    row_start=0,
                    row_end=1,
                    flat_text='Product\tUnit price (USD)\nWidget\t10 USD',
                ),
                _stream_item('paragraph', text='Net 15 days.', flat_text='Net 15 days.'),
            ],
        )

        blocks = OrderedBlockBuilder().build(
            result, [_chunk(chunk_text)], company_id=COMPANY, version_id='version-1'
        )

        assert len(blocks) == 3
        assert [block.chunk_id for block in blocks] == [
            str(_chunk(chunk_text).chunk_id),
            str(_chunk(chunk_text).chunk_id),
            None,
        ]
        assert (blocks[0].chunk_body_start, blocks[0].chunk_body_end) == (0, 12)
        assert (blocks[1].table_row_start, blocks[1].table_row_end) == (0, 1)
        assert [block.first_block_order for block in blocks[:2]] == [0, 0]
        assert [block.last_block_order for block in blocks[:2]] == [1, 1]

    def test_word_bold_numbered_heading_rule(self) -> None:
        rule = WordHeadingRule(
            max_words=3,
            numbering_pattern=r'^(\d+(?:\.\d+)*)\.?\s+',
            bold_only=True,
            no_trailing_full_stop=True,
        )
        assert rule.level_for('2. Pricing', is_bold=True) == 1
        assert rule.level_for('2.1 Unit price', is_bold=True) == 2
        assert rule.level_for('2. Pricing details now', is_bold=True) is None
        assert rule.level_for('2. Pricing.', is_bold=True) is None
        assert rule.level_for('2. Pricing', is_bold=False) is None

    def test_style_heading_levels(self) -> None:
        result = ReaderResult(
            text='Title\nSecond\nThird\nBody',
            ordered_stream=[
                _stream_item('heading', text='Title', style='Title', flat_text='Title'),
                _stream_item('heading', text='Second', style='Heading 2', flat_text='Second'),
                _stream_item('heading', text='Third', style='Heading 4', flat_text='Third'),
                _stream_item('paragraph', text='Body', flat_text='Body'),
            ],
        )
        blocks = OrderedBlockBuilder().build(result, [], company_id=COMPANY, version_id='version-1')
        assert [block.heading_level for block in blocks] == [1, 2, 3, None]

    def test_fallback_from_flat_text_when_stream_absent(self) -> None:
        result = ReaderResult(text='First paragraph\nSecond paragraph')
        blocks = OrderedBlockBuilder().build(result, [], company_id=COMPANY, version_id='version-1')
        assert [block.text for block in blocks] == ['First paragraph', 'Second paragraph']
        assert [(block.start_char, block.end_char) for block in blocks] == [(0, 15), (16, 32)]

    def test_utf16_offsets_with_supplementary_characters(self) -> None:
        first = 'Summary 😀'
        second = 'Detail'
        result = ReaderResult(
            text=f'{first}\n{second}',
            ordered_stream=[
                _stream_item('paragraph', text=first, flat_text=first),
                _stream_item('paragraph', text=second, flat_text=second),
            ],
        )
        blocks = OrderedBlockBuilder().build(result, [], company_id=COMPANY, version_id='version-1')
        assert (blocks[0].start_char, blocks[0].end_char) == (0, 10)
        assert (blocks[1].start_char, blocks[1].end_char) == (11, 17)
