"""Contract rules for ordered-block highlights, headings and windowed offsets."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from finsight.entrypoints.api.source_viewer_response import SourceViewerResponse

FIXTURE = Path(__file__).resolve().parents[1] / 'fixtures' / 'source_viewer' / 'invoice.json'


def _payload() -> dict[str, Any]:
    return {
        'schema_version': 1,
        'status': 'available',
        'document_id': 'd1',
        'document_title': 'Supply Agreement',
        'document_version': 'v1',
        'version_number': 1,
        'page_number': None,
        'page_count': None,
        'sheet_name': None,
        'category': 'contract',
        'period': None,
        'document_status': 'final',
        'needs_review': False,
        'needs_review_reason': None,
        'newer_version_available': False,
        'newer_version_id': None,
        'original_available': False,
        'citation_locator': None,
        'blocks': [
            {
                'block_type': 'heading',
                'level': 1,
                'text': '2. Pricing',
                'start_char': 10,
                'end_char': 20,
            },
            {
                'block_type': 'paragraph',
                'text': 'Steel rods are priced per ton.',
                'start_char': 21,
                'end_char': 51,
            },
            {'block_type': 'table', 'table_id': 't1', 'start_char': 52, 'end_char': 52},
            {
                'block_type': 'paragraph',
                'text': 'Payment is net 30 days.',
                'start_char': 52,
                'end_char': 75,
            },
        ],
        'tables': [
            {
                'table_id': 't1',
                'headers': ['Product', 'Price'],
                'rows': [['Steel rods', '120']],
                'column_types': ['text', 'number'],
                'notes': [],
                'title': None,
                'units': 'USD',
                'currency': 'USD',
                'needs_review': False,
                'needs_review_reason': None,
                'row_offset': 0,
                'total_rows': 1,
                'rows_truncated': False,
            }
        ],
        'highlight': {
            'highlight_type': 'text',
            'start_char': 21,
            'end_char': 30,
            'table_id': None,
            'region': None,
            'row_index': None,
            'col_index': None,
        },
        'highlights': [
            {
                'highlight_type': 'text',
                'start_char': 21,
                'end_char': 30,
                'table_id': None,
                'region': None,
                'row_index': None,
                'col_index': None,
            }
        ],
    }


@pytest.mark.contract
class TestOrderedBlockHighlightsContract:
    def test_window_with_heading_zero_length_table_ref_and_highlights(self) -> None:
        parsed = SourceViewerResponse.model_validate(_payload())
        assert parsed.highlights[0] == parsed.highlight
        assert parsed.blocks[0].model_dump()['level'] == 1  # type: ignore[attr-defined]

    @pytest.mark.parametrize('level', [0, 4])
    def test_heading_level_is_closed_to_one_through_three(self, level: int) -> None:
        data = _payload()
        data['blocks'][0]['level'] = level  # type: ignore[index]
        with pytest.raises(ValidationError):
            SourceViewerResponse.model_validate(data)

    def test_heading_text_is_counted_in_highlight_offsets(self) -> None:
        data = _payload()
        data['highlights'] = [
            {
                'highlight_type': 'text',
                'start_char': 12,
                'end_char': 20,
                'table_id': None,
                'region': None,
                'row_index': None,
                'col_index': None,
            }
        ]
        data['highlight'] = data['highlights'][0]
        assert SourceViewerResponse.model_validate(data).highlight is not None

    def test_table_ref_must_be_zero_length_at_its_position(self) -> None:
        data = _payload()
        data['blocks'][2]['end_char'] = 53  # type: ignore[index]
        with pytest.raises(ValidationError, match='zero-length'):
            SourceViewerResponse.model_validate(data)

    def test_blocks_must_be_ordered_without_overlaps(self) -> None:
        data = _payload()
        data['blocks'][1]['start_char'] = 20  # type: ignore[index]
        data['blocks'][1]['end_char'] = 50  # type: ignore[index]
        with pytest.raises(ValidationError, match='ordered'):
            SourceViewerResponse.model_validate(data)

    def test_every_highlight_entry_is_validated(self) -> None:
        data = _payload()
        data['highlights'].append(
            {
                'highlight_type': 'text',
                'start_char': 21,
                'end_char': 999,
                'table_id': None,
                'region': None,
                'row_index': None,
                'col_index': None,
            }
        )
        with pytest.raises(ValidationError, match='highlight'):
            SourceViewerResponse.model_validate(data)

    def test_primary_highlight_must_match_first_entry(self) -> None:
        data = _payload()
        other = copy.deepcopy(data['highlight'])
        other['start_char'] = 52
        other['end_char'] = 60
        data['highlight'] = other
        with pytest.raises(ValidationError, match='primary'):
            SourceViewerResponse.model_validate(data)

    def test_text_highlight_spanning_table_is_split_per_text_block(self) -> None:
        data = _payload()
        data['highlights'] = [
            {
                'highlight_type': 'text',
                'start_char': 21,
                'end_char': 51,
                'table_id': None,
                'region': None,
                'row_index': None,
                'col_index': None,
            },
            {
                'highlight_type': 'table',
                'start_char': 52,
                'end_char': 52,
                'table_id': 't1',
                'region': 'row',
                'row_index': 0,
                'col_index': None,
            },
            {
                'highlight_type': 'text',
                'start_char': 52,
                'end_char': 60,
                'table_id': None,
                'region': None,
                'row_index': None,
                'col_index': None,
            },
        ]
        data['highlight'] = data['highlights'][0]
        assert len(SourceViewerResponse.model_validate(data).highlights) == 3

    def test_table_highlight_offsets_equal_table_ref_position(self) -> None:
        data = _payload()
        data['highlights'] = [
            {
                'highlight_type': 'table',
                'start_char': 51,
                'end_char': 52,
                'table_id': 't1',
                'region': 'row',
                'row_index': 0,
                'col_index': None,
            }
        ]
        data['highlight'] = data['highlights'][0]
        with pytest.raises(ValidationError, match='zero-length'):
            SourceViewerResponse.model_validate(data)

    def test_existing_invoice_fixture_uses_zero_length_table_refs(self) -> None:
        payload = __import__('json').loads(FIXTURE.read_text(encoding='utf-8'))
        refs = [b for b in payload['blocks'] if b['block_type'] == 'table']
        assert refs and all(b['start_char'] == b['end_char'] for b in refs)
