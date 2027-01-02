"""End-to-end citation-to-highlight derivation for the source viewer (issue #614)."""

from __future__ import annotations

from typing import Any

from finsight.core.security.citation_locator import mint_citation_locator
from finsight.entrypoints.api.source_viewer_response import SourceViewerResponse
from tests.unit.application.source_viewer.test_source_viewer_v1_contract import (
    SECRET,
    _locator,
    _run,
    _viewer,
)


def _ask_style_locator(**claims: Any) -> str:
    """Mint a locator shaped like AskQuestion's default (chunk_highlight=off) output."""
    return mint_citation_locator(
        secret=SECRET,
        company_id='co1',
        document_version='v1',
        chunk_id='c1',
        type='chunk',
        page_number=1,
        **claims,
    )


def test_default_chunk_citation_marks_the_cited_chunk_in_yellow() -> None:
    body = 'Steel rods are priced per ton.'
    data = _run(
        _viewer(chunk_text=body),
        citation_locator=_ask_style_locator(),
    )
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] == {
        'highlight_type': 'text',
        'start_char': 0,
        'end_char': len(body),
        'table_id': None,
        'region': None,
        'row_index': None,
        'col_index': None,
    }
    assert data['blocks'][0]['text'] == body


def test_chunk_span_locator_maps_body_relative_offsets_with_header_prefix() -> None:
    header = '2. Pricing\r\n'
    body = 'Steel rods are priced per ton.'
    raw = header + body
    locator = _locator(
        'co1',
        'v1',
        'c1',
        t='chunk_span',
        s=0,
        e=len(body),
    )
    data = _run(
        _viewer(chunk_text=raw, context_header=header),
        citation_locator=locator,
    )
    assert SourceViewerResponse.model_validate(data)
    normalized = data['blocks'][0]['text']
    assert normalized == header.replace('\r\n', '\n') + body
    assert normalized[data['highlight']['start_char'] : data['highlight']['end_char']] == body


def test_chunk_span_locator_without_header_uses_plain_text_offsets() -> None:
    body = 'Payment is net 30 days.'
    substring = 'net 30 days'
    locator = _locator(
        'co1',
        'v1',
        'c1',
        t='chunk_span',
        s=body.index(substring),
        e=body.index(substring) + len(substring),
    )
    data = _run(_viewer(chunk_text=body), citation_locator=locator)
    assert data['highlight']['highlight_type'] == 'text'
    assert body[data['highlight']['start_char'] : data['highlight']['end_char']] == substring


def test_out_of_bounds_span_is_not_fabricated() -> None:
    body = 'Short text.'
    locator = _locator('co1', 'v1', 'c1', t='chunk_span', s=100, e=200)
    data = _run(_viewer(chunk_text=body), citation_locator=locator)
    assert data['highlight'] is None
    assert data['highlights'] == []


def test_mismatched_context_header_does_not_shift_body_span() -> None:
    # Body-relative spans must never be applied to header text when the stored
    # header cannot be verified against the displayed text.
    header = '2. Pricing\r\n'
    body = 'Steel rods are priced per ton.'
    locator = _locator('co1', 'v1', 'c1', t='chunk_span', s=0, e=len(body))
    data = _run(
        _viewer(chunk_text=header + body, context_header='9. Stale header\r\n'),
        citation_locator=locator,
    )
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight'] is None
    assert data['highlights'] == []


def test_utf16_offsets_in_chunk_span_and_default_highlight() -> None:
    body = 'Δμ Steel rods are priced per ton.'
    prefix_utf16 = len('Δμ '.encode('utf-16-le')) // 2
    substring = 'Steel rods are priced per ton.'
    locator = _locator(
        'co1',
        'v1',
        'c1',
        t='chunk_span',
        s=prefix_utf16,
        e=prefix_utf16 + len(substring),
    )
    data = _run(_viewer(chunk_text=body), citation_locator=locator)
    assert body[data['highlight']['start_char'] : data['highlight']['end_char']] == substring

    plain = _run(_viewer(chunk_text=body), citation_locator=_ask_style_locator())
    assert plain['highlight']['end_char'] == len(body.encode('utf-16-le')) // 2


def test_table_citation_with_row_index_highlights_the_cited_row() -> None:
    table = {
        'table_id': 'ratios',
        'headers': ['Metric', 'FY2025'],
        'rows': [['Gross margin', '42.5%'], ['Net margin', '12.0%']],
        'units': 'percent',
        'column_types': ['text', 'percent'],
    }
    locator = mint_citation_locator(
        secret=SECRET,
        company_id='co1',
        document_version='v1',
        table_id='ratios',
        type='table',
        page_number=1,
        char_start=1,
        char_end=None,
    )
    data = _run(_viewer(chunk_text='', tables=[table]), citation_locator=locator)
    assert SourceViewerResponse.model_validate(data)
    assert data['highlight']['highlight_type'] == 'table'
    assert data['highlight']['table_id'] == 'ratios'
    assert data['highlight']['region'] == 'row'
    assert data['highlight']['row_index'] == 1
