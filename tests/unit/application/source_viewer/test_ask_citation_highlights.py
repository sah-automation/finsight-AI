"""Ask citation-to-source-viewer highlight paths for issue #614."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from finsight.application.ask_question import AskQuestion
from finsight.application.source_viewer._v1_highlights import build_cited_chunk_highlight
from finsight.application.source_viewer.source_viewer_context import SourceViewerContext
from finsight.core.security.citation_locator import decode_citation_locator
from finsight.entrypoints.api.source_viewer_response import SourceViewerResponse
from tests.unit.application.ask_question.test_ask_question_orchestration import (
    _LLM,
    _Cache,
    _Embedding,
    _Metrics,
    _Reranker,
    _Tracing,
    _Waiting,
)
from tests.unit.application.ask_question.test_chunk_highlight_wiring import (
    ANSWER,
    BODY,
    _ChunkSearch,
    _config,
    _context,
)
from tests.unit.application.source_viewer.test_chunk_span_highlight import _ask_style_locator
from tests.unit.application.source_viewer.test_source_viewer_v1_contract import (
    SECRET,
    _locator,
    _run,
    _viewer,
)

if TYPE_CHECKING:
    from finsight.application.source_viewer import SourceViewer

CHUNK_ID = 'chunk-1'


def _ask_citations(highlight: str) -> list[Any]:
    orchestrator = AskQuestion(
        config=_config(highlight=highlight),
        llm_gateway=_LLM(answer=ANSWER),
        embedding_provider=_Embedding(),
        hybrid_search=_ChunkSearch(),
        reranker=_Reranker(),
        metric_repository=_Metrics(),
        answer_cache=_Cache(),
        waiting_line=_Waiting(),
        tracing=_Tracing(),
        signing_key=SECRET,
    )
    return getattr(asyncio.run(orchestrator.run(_context(), 'What is the price?')), 'citations', [])


def _ask_viewer(extra_chunks: list[dict[str, Any]] | None = None) -> SourceViewer:
    chunks = [
        {
            'chunk_id': CHUNK_ID,
            'version_id': 'v1',
            'page_number': 1,
            'text': BODY,
            'context_header': '2. Pricing\n',
            'is_active': True,
            'needs_review': False,
        },
        *(extra_chunks or []),
    ]
    return _viewer(chunks=chunks)


def test_switch_off_default_ask_citation_highlights_the_cited_body() -> None:
    citations = _ask_citations('off')
    assert citations
    claims = decode_citation_locator(citations[0].citation_locator)
    assert claims['t'] == 'chunk'

    data = _run(_ask_viewer(), citation_locator=citations[0].citation_locator)
    assert SourceViewerResponse.model_validate(data)
    text = data['blocks'][0]['text']
    assert text == BODY
    highlight = data['highlight']
    assert highlight is not None
    # Header is excluded; the whole cited body is marked, never a guessed sub-span.
    assert highlight['start_char'] == len('2. Pricing\n')
    assert text[highlight['start_char'] : highlight['end_char']] == BODY[len('2. Pricing\n') :]


def test_switch_on_ask_citation_highlights_only_the_answer_span() -> None:
    citations = _ask_citations('on')
    assert citations
    claims = decode_citation_locator(citations[0].citation_locator)
    assert claims['t'] == 'chunk_span'

    data = _run(_ask_viewer(), citation_locator=citations[0].citation_locator)
    assert SourceViewerResponse.model_validate(data)
    text = data['blocks'][0]['text']
    highlight = data['highlight']
    assert highlight is not None
    assert text[highlight['start_char'] : highlight['end_char']] == ANSWER


def test_citation_does_not_highlight_text_from_another_chunk() -> None:
    other = {
        'chunk_id': 'c2',
        'version_id': 'v1',
        'page_number': 1,
        'text': 'Other chunk: confidential terms.',
        'is_active': True,
        'needs_review': False,
    }
    chunks = [
        {
            'chunk_id': 'c1',
            'version_id': 'v1',
            'page_number': 1,
            'text': BODY,
            'context_header': '2. Pricing\n',
            'is_active': True,
            'needs_review': False,
        },
        other,
    ]
    data = _run(_viewer(chunks=chunks), citation_locator=_ask_style_locator())
    assert SourceViewerResponse.model_validate(data)
    text = data['blocks'][0]['text']
    highlight = data['highlight']
    assert highlight is not None
    assert text == BODY
    assert 'Other chunk' not in text[highlight['start_char'] : highlight['end_char']]
    assert highlight['end_char'] <= len(BODY)

    # A locator naming a different chunk than the resolved chunk must not mark it.
    ctx = SourceViewerContext(
        text=BODY,
        chunk_obj={'chunk_id': 'c1', 'context_header': '2. Pricing\n'},
        locator_payload={'c': 'c2'},
    )
    assert build_cited_chunk_highlight(ctx, BODY) is None


def test_aggregate_view_without_resolved_chunk_has_no_fabricated_highlight() -> None:
    # No chunk_id in the locator -> run_aggregate concatenates chunks; no single
    # chunk can be attributed, so no highlight is invented.
    data = _run(_ask_viewer(), citation_locator=_locator('co1', 'v1', None))
    assert data['highlight'] is None
    assert data['highlights'] == []


def test_table_row_and_cell_highlights_stay_tight() -> None:
    table = {
        'table_id': 'ratios',
        'headers': ['Metric', 'FY2025'],
        'rows': [['Gross margin', '42.5%'], ['Net margin', '12.0%']],
        'units': 'percent',
        'column_types': ['text', 'percent'],
    }
    row_locator = _locator('co1', 'v1', 'ratios', t='table', c='ratios', s=1)
    row_data = _run(_viewer(chunk_text='', tables=[table]), citation_locator=row_locator)
    ref = next(block for block in row_data['blocks'] if block['block_type'] == 'table')
    assert row_data['highlight'] == {
        'highlight_type': 'table',
        'start_char': ref['start_char'],
        'end_char': ref['end_char'],
        'table_id': 'ratios',
        'region': 'row',
        'row_index': 1,
        'col_index': None,
    }

    cell_locator = _locator('co1', 'v1', 'ratios', t='table', c='ratios', s=1, e=0)
    cell_data = _run(_viewer(chunk_text='', tables=[table]), citation_locator=cell_locator)
    assert cell_data['highlight']['region'] == 'row'
    assert cell_data['highlight']['row_index'] == 1
    assert cell_data['highlight']['col_index'] == 0

    out_of_range = _locator('co1', 'v1', 'ratios', t='table', c='ratios', s=9)
    missing_data = _run(_viewer(chunk_text='', tables=[table]), citation_locator=out_of_range)
    assert missing_data['highlight'] is None


def test_utf16_emoji_and_crlf_header_offsets_remain_consistent() -> None:
    header = '2. Pricing\r\n'
    body = '🔩 Δμ Steel rods are priced per ton.'
    body_utf16 = len(body.encode('utf-16-le')) // 2
    prefix = len('🔩 Δμ '.encode('utf-16-le')) // 2
    locator = _locator('co1', 'v1', 'c1', t='chunk_span', s=prefix, e=body_utf16)
    data = _run(
        _viewer(chunk_text=header + body, context_header=header),
        citation_locator=locator,
    )
    text = data['blocks'][0]['text']
    assert text == '2. Pricing\n' + body
    highlight = data['highlight']
    assert highlight is not None
    assert text[highlight['start_char'] : highlight['end_char']] == body[prefix:]
