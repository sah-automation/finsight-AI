"""E2E regression tests: Ask citation highlights must mark the cited fact only."""

from __future__ import annotations

import asyncio
from typing import Any

from finsight.application.ask_question import AskQuestion
from finsight.core.security.citation_locator import decode_citation_locator
from finsight.entrypoints.api.source_viewer_response import SourceViewerResponse
from tests.unit.application.ask_question.test_ask_question_orchestration import (
    _LLM,
    _Cache,
    _Embedding,
    _Metrics,
    _Reranker,
    _Search,
    _Tracing,
    _Waiting,
)
from tests.unit.application.ask_question.test_chunk_highlight_wiring import _context
from tests.unit.application.source_viewer.test_source_viewer_v1_contract import (
    SECRET,
    _run,
    _viewer,
)
from tests.unit.core.config.test_config_validation import _base_config, _make

HEADER = 'Supply Contract — 2. Pricing\r\n'
CHUNK_TEXT = (
    HEADER
    + 'Steel rods 10mm are priced at 120.00 USD per unit. '
    + 'Minimum order quantity is 100 units. '
    + 'Payment is net 30 days after delivery.'
)
ANSWER = 'The minimum order for Steel rods 10mm is 100 units.'
RELEVANT = 'Minimum order quantity is 100 units.'


class _ChunkSearch(_Search):
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or [
            {
                'document_id': 'd1',
                'document_version': 'v1',
                'chunk_id': 'c1',
                'page_number': 1,
                'score': 0.9,
                'text': CHUNK_TEXT,
                'context_header': HEADER,
            }
        ]

    async def search(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        return self.rows


def _legacy_config(*, highlight: str = 'on') -> Any:
    data = _base_config()
    data['switches']['ordered_blocks'] = 'legacy_flattened'
    data['switches']['chunk_highlight'] = highlight
    return _make(data)


def _ask_citation(
    *,
    answer: str = ANSWER,
    rows: list[dict[str, Any]] | None = None,
    highlight: str = 'on',
) -> str:
    orchestrator = AskQuestion(
        config=_legacy_config(highlight=highlight),
        llm_gateway=_LLM(answer=answer),
        embedding_provider=_Embedding(),
        hybrid_search=_ChunkSearch(rows),
        reranker=_Reranker(),
        metric_repository=_Metrics(),
        answer_cache=_Cache(),
        waiting_line=_Waiting(),
        tracing=_Tracing(),
        signing_key=SECRET,
    )
    result = asyncio.run(orchestrator.run(_context(), 'What is the minimum order?'))
    return result.citations[0].citation_locator


def _utf16_slice(text: str, start: int, end: int) -> str:
    """Slice by UTF-16 offsets the same way the browser's JS string does."""
    prefixes = [0]
    for char in text:
        prefixes.append(prefixes[-1] + (2 if ord(char) > 0xFFFF else 1))
    return text[prefixes.index(start) : prefixes.index(end)]


def _viewer_data(
    locator: str, *, chunk_text: str = CHUNK_TEXT, tables: list[Any] | None = None
) -> dict[str, Any]:
    return _run(
        _viewer(chunk_text=chunk_text, context_header=HEADER, tables=tables),
        citation_locator=locator,
    )


def test_legacy_citation_marks_only_the_relevant_sentence() -> None:
    locator = _ask_citation()
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'chunk_span'
    data = _viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    highlight = data['highlight']
    assert highlight is not None
    text = data['blocks'][0]['text']
    marked = text[highlight['start_char'] : highlight['end_char']]
    assert marked == RELEVANT
    assert '120.00 USD' not in marked
    assert 'Payment is net 30' not in marked


def test_no_matching_sentence_never_highlights_the_whole_chunk() -> None:
    locator = _ask_citation(answer='The terms are specified in the cited document.')
    claims = decode_citation_locator(locator)
    assert claims['t'] != 'chunk_span'
    assert claims['s'] is None
    assert claims['e'] is None
    data = _viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is None
    assert data['highlights'] == []


def test_utf16_and_crlf_e2e_marks_exact_sentence() -> None:
    body = '🔩 Pricing for Steel rods 10mm. Minimum order is 100 units.'
    chunk_text = HEADER + body
    answer = 'Minimum order is 100 units.'
    locator = _ask_citation(
        answer=answer,
        rows=[
            {
                'document_id': 'd1',
                'document_version': 'v1',
                'chunk_id': 'c1',
                'page_number': 1,
                'score': 0.9,
                'text': chunk_text,
                'context_header': HEADER,
            }
        ],
    )
    data = _viewer_data(locator, chunk_text=chunk_text)
    assert SourceViewerResponse.model_validate(data)
    text = data['blocks'][0]['text']
    assert text == HEADER.replace('\r\n', '\n') + body
    highlight = data['highlight']
    assert highlight is not None
    assert _utf16_slice(text, highlight['start_char'], highlight['end_char']) == answer


def test_ask_table_citation_never_passes_char_offset_as_row_index() -> None:
    table = {
        'table_id': 't1',
        'headers': ['Metric', 'Value'],
        'rows': [['Minimum order', '100'], ['Price', '120.00']],
        'units': 'units',
    }
    locator = _ask_citation(
        answer='The minimum order appears in the cited table.',
        rows=[
            {
                'document_id': 'd1',
                'document_version': 'v1',
                'table_id': 't1',
                'page_number': 1,
                'score': 0.9,
                'text': '',
                'start_char': 1,
                'end_char': 1,
            }
        ],
    )
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'table'
    assert claims['s'] is None
    assert claims['e'] is None
    data = _viewer_data(locator, chunk_text='', tables=[table])
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is None


def test_switch_off_never_fabricates_whole_chunk_highlight() -> None:
    locator = _ask_citation(highlight='off')
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'chunk'
    data = _viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is None
    assert data['highlights'] == []


PRICING_TABLE: dict[str, Any] = {
    'table_id': 't1',
    'headers': ['Item', 'Unit price', 'Minimum order'],
    'rows': [
        ['Steel rods 10mm', '120.00', '100'],
        ['Steel rods 12mm', '140.00', '250'],
        ['Steel plates', '95.00', '50'],
    ],
    'units': 'units',
}


def _ask_table_citation(
    *,
    answer: str,
    table: dict[str, Any] | None = None,
    highlight: str = 'on',
) -> str:
    chosen = table if table is not None else PRICING_TABLE
    table_data = chosen.get('payload') or chosen
    headers = table_data.get('headers', [])
    rows = table_data.get('rows', [])

    def _line(row: Any) -> str:
        cells = [row.get(header) for header in headers] if isinstance(row, dict) else row
        return ' | '.join(str(cell) for cell in cells)

    flattened = '\n'.join(_line(line) for line in [headers, *rows])
    return _ask_citation(
        answer=answer,
        rows=[
            {
                'document_id': 'd1',
                'document_version': 'v1',
                'table_id': chosen['table_id'],
                'page_number': 1,
                'score': 0.9,
                'text': flattened,
                'headers': chosen.get('headers', []),
                'rows': chosen.get('rows', []),
                'payload': chosen.get('payload'),
            }
        ],
        highlight=highlight,
    )


def _table_viewer_data(locator: str, table: dict[str, Any] | None = None) -> dict[str, Any]:
    return _viewer_data(
        locator, chunk_text='', tables=[table if table is not None else PRICING_TABLE]
    )


def test_table_citation_highlights_the_cited_row_for_minimum_order_question() -> None:
    locator = _ask_table_citation(answer='The minimum order for Steel rods 10mm is 100 units.')
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'table'
    assert claims['s'] == 0
    assert claims['e'] is None
    data = _table_viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    table_block = next(block for block in data['blocks'] if block['block_type'] == 'table')
    assert data['highlight'] == {
        'highlight_type': 'table',
        'start_char': table_block['start_char'],
        'end_char': table_block['end_char'],
        'table_id': 't1',
        'region': 'row',
        'row_index': 0,
        'col_index': None,
    }


def test_table_citation_highlights_the_single_numeric_answer_cell() -> None:
    locator = _ask_table_citation(answer='100')
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'table'
    assert claims['s'] == 0
    assert claims['e'] == 2
    data = _table_viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is not None
    assert data['highlight']['region'] == 'row'
    assert data['highlight']['row_index'] == 0
    assert data['highlight']['col_index'] == 2


def test_table_citation_with_unmatched_answer_never_highlights_a_row() -> None:
    locator = _ask_table_citation(answer='The terms are specified in the cited document.')
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'table'
    assert claims['s'] is None
    assert claims['e'] is None
    data = _table_viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is None


def test_table_citation_matches_nested_payload_and_dict_rows_for_ocr_tables() -> None:
    table = {
        'table_id': 'ocr-1',
        'payload': {
            'headers': ['Material', 'Minimum order'],
            'rows': [
                {'Material': 'Steel rods 10mm', 'Minimum order': 100},
                {'Material': 'Copper wire', 'Minimum order': 500},
            ],
        },
    }
    locator = _ask_table_citation(
        table=table, answer='The minimum order for Steel rods 10mm is 100 units.'
    )
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'table'
    assert claims['s'] == 0
    viewer_table = {
        'table_id': 'ocr-1',
        'headers': ['Material', 'Minimum order'],
        'rows': [['Steel rods 10mm', '100'], ['Copper wire', '500']],
        'units': 'units',
    }
    data = _table_viewer_data(locator, viewer_table)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is not None
    assert data['highlight']['row_index'] == 0
    assert data['highlight']['col_index'] is None


def test_table_citation_switch_off_never_mints_row_or_cell_index() -> None:
    locator = _ask_table_citation(answer='100', highlight='off')
    claims = decode_citation_locator(locator)
    assert claims['t'] == 'table'
    assert claims['s'] is None
    assert claims['e'] is None
    data = _table_viewer_data(locator)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is None
