"""Derive a confident table row/cell highlight from an answer (pure domain).

Given the generated answer and a candidate table's headers and rows, this
service returns the zero-based row index and, for a single numeric cell answer,
the column index. When no row matches confidently, it returns ``None`` so the
viewer never invents a highlight.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from .chunk_highlight_service import (
    _LONG_WORD_WEIGHT,
    _NUMERIC_WEIGHT,
    answer_sentence_tokens,
    score_segment,
    tokenize,
)

_Token = tuple[str, int, int, float]


def _cell_text(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, Decimal):
        return format(value, 'f')
    if isinstance(value, float):
        return format(Decimal(str(value)), 'f')
    return str(value)


def _normalize_table(
    headers: Sequence[Any], rows: Sequence[Any]
) -> tuple[list[str], list[list[str]]]:
    """Normalize headers and rows to lists of strings.

    If headers are empty but rows exist, synthesize column headers like the viewer.
    """
    labels = [_cell_text(header) for header in headers]
    normalized: list[list[str]] = []
    width = len(labels)
    for row in rows:
        if isinstance(row, Mapping):
            if labels:
                cells = [_cell_text(row.get(label)) for label in labels]
            else:
                # No headers yet; use row's keys as headers if it's the first row.
                if not normalized and row:
                    labels = [str(key) for key in row]
                    width = len(labels)
                cells = [_cell_text(row.get(label)) for label in labels]
        elif isinstance(row, (list, tuple)):
            cells = [_cell_text(cell) for cell in row]
            if width:
                cells = cells[:width]
                if len(cells) < width:
                    # Viewer moves single-cell footnote rows to notes, so they
                    # do not consume a body row index.
                    if sum(bool(cell.strip()) for cell in cells) == 1:
                        continue
                    cells.extend([''] * (width - len(cells)))
            elif not width and cells:
                # First row defines width when no headers.
                width = len(cells)
                labels = [f'Column {i + 1}' for i in range(width)]
        else:
            continue
        normalized.append(cells)
    # Match source-viewer normalisation: extractors sometimes repeat the header row.
    if (
        normalized
        and labels
        and [cell.strip() for cell in normalized[0]] == [label.strip() for label in labels]
    ):
        normalized = normalized[1:]
    return labels, normalized


def _best_score(sentences: Sequence[Sequence[_Token]], tokens: Sequence[_Token]) -> float | None:
    scores = [
        score for sentence in sentences if (score := score_segment(sentence, tokens)) is not None
    ]
    return max(scores, default=None)


def _is_cell_answer(sentences: Sequence[Sequence[_Token]], cell_tokens: Sequence[_Token]) -> bool:
    """Return True if the answer uniquely maps to this cell (numeric or distinctive)."""
    # Collect all answer tokens with their weights.
    answer_weighted: dict[str, float] = {}
    for sentence in sentences:
        for token, _, _, weight in sentence:
            if weight > 0:
                answer_weighted[token] = answer_weighted.get(token, 0.0) + weight
    if not answer_weighted:
        return False

    # Check if all significant answer tokens appear in this cell.
    cell_tokens_weighted: dict[str, float] = {}
    for token, _, _, weight in cell_tokens:
        if weight > 0:
            cell_tokens_weighted[token] = cell_tokens_weighted.get(token, 0.0) + weight

    # Every answer token with weight >= 1 must be present in the cell.
    for token, weight in answer_weighted.items():
        if weight >= _LONG_WORD_WEIGHT and token not in cell_tokens_weighted:
            return False

    # Cell must not have extra numeric tokens not in answer.
    for token, weight in cell_tokens_weighted.items():
        if weight >= _NUMERIC_WEIGHT and token not in answer_weighted:
            return False

    return True


def _find_best_cell(
    sentences: Sequence[Sequence[_Token]], normalized: Sequence[Sequence[str]]
) -> tuple[int, int, float] | None:
    """Find the highest-scoring cell across all rows. Returns (row, col, score).

    Returns None if there's a tie for the highest score (fail-loudly).
    """
    best: tuple[int, int, float] | None = None
    tie = False
    for row_index, cells in enumerate(normalized):
        for col_index, cell in enumerate(cells):
            cell_toks = tokenize(cell)
            if not cell_toks:
                continue
            score = _best_score(sentences, cell_toks)
            if score is not None:
                if best is None or score > best[2]:
                    best = (row_index, col_index, score)
                    tie = False
                elif score == best[2]:
                    tie = True
    if tie or best is None:
        return None
    return best


class TableHighlightService:
    """Derive one row or single numeric cell index for a table citation."""

    def compute(
        self,
        *,
        answer: str,
        headers: Sequence[Any],
        rows: Sequence[Any],
    ) -> tuple[int, int | None] | None:
        """Return ``(row_index, col_index_or_none)`` only for a confident match.

        Finds the single best-matching cell; its row = row_index, column = col_index.
        If the answer uniquely maps to that cell, return both indices; otherwise return row only.
        """
        _labels, normalized = _normalize_table(headers, rows)
        sentences = answer_sentence_tokens(answer)
        if not normalized or not sentences:
            return None
        best = _find_best_cell(sentences, normalized)
        if best is None:
            return None
        row_index, col_index, _score = best
        # Verify the cell still meets minimum thresholds to avoid false positives.
        cell_tokens = tokenize(normalized[row_index][col_index])
        if _is_cell_answer(sentences, cell_tokens):
            return row_index, col_index
        return row_index, None


__all__ = ['TableHighlightService']
