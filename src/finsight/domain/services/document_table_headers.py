"""Header-row normalisation shared by ingestion and answer blocks.

Readers disagree on where column labels live: some set ``headers`` and repeat
the labels in ``rows[0]``, while others (Textract, pdfplumber) leave
``headers`` empty and keep the labels as the first row. This module resolves
both shapes into one canonical representation.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

HEADER_INFERENCE_MIN_ROWS = 2


def _is_numeric_like(value: Any) -> bool:
    """True for numbers or strings that are clearly numeric values."""
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float, Decimal)):
        return True
    if not isinstance(value, str):
        return False
    cleaned = value.strip().replace(',', '').replace('$', '').replace('%', '')
    if not cleaned or cleaned in {'-', '+', '.', '-.', '+.'}:
        return False
    try:
        float(cleaned)
    except ValueError:
        return False
    else:
        return True


def _has_numeric_data(rows: list[Any]) -> bool:
    for row in rows[1:]:
        cells = row if isinstance(row, (list, tuple)) else [row]
        if any(_is_numeric_like(cell) for cell in cells):
            return True
    return False


def resolve_headers(headers: list[Any], rows: list[Any]) -> tuple[list[Any], list[Any]]:
    """Return canonical ``(headers, rows)``.

    When ``headers`` are present, an identical first data row is removed. When
    they are absent, the first row is promoted only when the signal is
    unambiguous: more than one data row, a first row made entirely of
    non-empty strings, and at least one numeric value in the remaining rows.
    """
    if headers:
        cleaned_rows = [
            row for row in rows if not (isinstance(row, (list, tuple)) and list(row) == headers)
        ]
        return headers, cleaned_rows

    if len(rows) < HEADER_INFERENCE_MIN_ROWS:
        return headers, rows

    first = rows[0]
    if not isinstance(first, (list, tuple)):
        return headers, rows
    if not first or not all(isinstance(cell, str) and cell.strip() for cell in first):
        return headers, rows
    if not _has_numeric_data(rows):
        return headers, rows

    return list(first), list(rows[1:])


__all__ = ['resolve_headers']
