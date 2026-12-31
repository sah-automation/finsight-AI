"""Answer-cache tests for structured block round-trip and format versioning."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from finsight.adapters.cache.answer_cache import AnswerCache
from finsight.core.types import CompanyId
from finsight.domain.entities.answer import Answer, ChartBlock, TableBlock, TextBlock
from finsight.domain.value_objects.citation import Citation

if TYPE_CHECKING:
    from collections.abc import Iterator

COMPANY = CompanyId('company-a')
CITATION = Citation(document_id='doc-1', document_version='v1', chunk_id='c1')


@pytest.fixture
def cache() -> Iterator[AnswerCache]:
    instance = AnswerCache(table=None)
    instance._memory = {}  # type: ignore[assignment]
    yield instance
    instance._memory = {}  # type: ignore[assignment]


def _answer() -> Answer:
    return Answer(
        company_id=COMPANY,
        question='Show revenue',
        answer='Revenue is up.',
        citations=[CITATION],
        blocks=[
            TextBlock(text='Revenue is up.', citations=[CITATION]),
            TableBlock(
                title='Revenue',
                headers=['Period', 'Value'],
                rows=[['2024-Q1', '100']],
                units='USD thousands',
                currency='USD',
                period='2024-Q1',
                highlighted_row=0,
                citations=[CITATION],
                source_table_id='kpi:revenue',
            ),
            ChartBlock(
                chart_id='revenue_trend',
                spec={'chart_type': 'trend_line'},
                series=[
                    {
                        'label': 'Revenue',
                        'data': ['100'],
                        'points': [{'value': '100', 'computation_status': 'computed'}],
                    }
                ],
                citations=[CITATION],
            ),
        ],
    )


@pytest.mark.asyncio
async def test_structured_blocks_survive_cache_round_trip(cache: AnswerCache) -> None:
    await cache.set(COMPANY, _answer(), question='Show revenue', document_stamp='stamp-1')

    result = await cache.get(COMPANY, question='Show revenue', document_stamp='stamp-1')

    assert isinstance(result, Answer)
    assert len(result.blocks) == 3
    assert isinstance(result.blocks[0], TextBlock)
    assert isinstance(result.blocks[1], TableBlock)
    assert result.blocks[1].units == 'USD thousands'
    assert result.blocks[1].currency == 'USD'
    assert result.blocks[1].period == '2024-Q1'
    assert isinstance(result.blocks[2], ChartBlock)
    assert result.blocks[2].series[0]['points'][0]['computation_status'] == 'computed'


@pytest.mark.asyncio
async def test_cache_format_version_mismatch_is_a_miss(cache: AnswerCache) -> None:
    await cache.set(COMPANY, _answer(), question='Show revenue', document_stamp='stamp-1')
    key = cache.build_key(COMPANY, question='Show revenue', document_stamp='stamp-1')
    cache._memory[COMPANY][key]['format_version'] = 1  # type: ignore[index]

    result = await cache.get(COMPANY, question='Show revenue', document_stamp='stamp-1')

    assert result is None


@pytest.mark.asyncio
async def test_cache_entries_are_written_with_current_format_version(
    cache: AnswerCache,
) -> None:
    await cache.set(COMPANY, _answer(), question='Show revenue', document_stamp='stamp-1')
    key = cache.build_key(COMPANY, question='Show revenue', document_stamp='stamp-1')

    item = cache._memory[COMPANY][key]  # type: ignore[index]
    assert item['format_version'] == cache._resolve_cache_format_version()


@pytest.mark.asyncio
async def test_cache_key_is_unchanged_by_block_format(cache: AnswerCache) -> None:
    first = cache.build_key(COMPANY, question='Show revenue', document_stamp='stamp-1')
    await cache.set(COMPANY, _answer(), question='Show revenue', document_stamp='stamp-1')
    second = cache.build_key(COMPANY, question='Show revenue', document_stamp='stamp-1')

    assert first == second
