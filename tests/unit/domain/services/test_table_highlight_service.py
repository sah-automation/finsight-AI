"""Unit tests for the pure table row/cell highlight derivation."""

from __future__ import annotations

from finsight.domain.services.table_highlight_service import TableHighlightService

HEADERS = ['Item', 'Unit price', 'Minimum order']
ROWS = [
    ['Steel rods 10mm', '120.00', '100'],
    ['Steel rods 12mm', '140.00', '250'],
    ['Steel plates', '95.00', '50'],
]


def test_matches_the_row_backing_the_answer() -> None:
    assert TableHighlightService().compute(
        answer='The minimum order for Steel rods 10mm is 100 units.',
        headers=HEADERS,
        rows=ROWS,
    ) == (0, None)


def test_matches_a_single_numeric_cell() -> None:
    assert TableHighlightService().compute(answer='100', headers=HEADERS, rows=ROWS) == (0, 2)


def test_returns_none_when_no_row_matches_confidently() -> None:
    assert (
        TableHighlightService().compute(
            answer='The terms are specified in the cited document.',
            headers=HEADERS,
            rows=ROWS,
        )
        is None
    )


def test_returns_none_when_two_rows_tie() -> None:
    assert (
        TableHighlightService().compute(
            answer='100',
            headers=HEADERS,
            rows=[['A', '10', '100'], ['B', '20', '100']],
        )
        is None
    )


def test_normalizes_repeated_header_footnote_and_dict_rows() -> None:
    assert TableHighlightService().compute(
        answer='100',
        headers=['Material', 'Minimum order'],
        rows=[
            ['Material', 'Minimum order'],
            ['Note: prices exclude tax'],
            {'Material': 'Steel rods 10mm', 'Minimum order': 100},
            {'Material': 'Copper wire', 'Minimum order': 500},
        ],
    ) == (0, 1)
