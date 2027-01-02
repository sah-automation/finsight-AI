"""Derive a confident table row/cell highlight from an answer (pure domain).

Given the generated answer and a candidate table's headers and rows, this
service returns the zero-based row index and, for a single numeric cell answer,
the column index. When no row matches confidently, it returns ``None`` so the
viewer never invents a highlight.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from .chunk_highlight_service import _NUMERIC_WEIGHT, answer_sentence_tokens, score_segment
from .chunk_highlight_service import _tokens as tokenize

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
    labels = [_cell_text(header) for header in headers]
    normalized: list[list[str]] = []
    width = len(labels)
    for row in rows:
        if isinstance(row, Mapping):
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
    """Only numeric answers that match one cell in full get cell granularity."""
    answer_tokens = [
        token[0] for sentence in sentences for token in sentence if token[3] >= _NUMERIC_WEIGHT
    ]
    weighted = [token[0] for sentence in sentences for token in sentence if token[3] > 0]
    if not answer_tokens or len(answer_tokens) != len(weighted):
        return False
    answer_counts = Counter(answer_tokens)
    cell_counts = Counter(token for token, _, _, weight in cell_tokens if weight >= _NUMERIC_WEIGHT)
    return all(cell_counts.get(token, 0) >= count for token, count in answer_counts.items())


def _rank_rows(
    sentences: Sequence[Sequence[_Token]], normalized: Sequence[Sequence[str]]
) -> tuple[int, list[list[_Token]]] | None:
    scored: list[tuple[int, float, list[list[_Token]]]] = []
    for row_index, cells in enumerate(normalized):
        cell_tokens = [tokenize(cell) for cell in cells]
        row_tokens = [token for tokens in cell_tokens for token in tokens]
        candidates = [
            _best_score(sentences, row_tokens),
            *(_best_score(sentences, t) for t in cell_tokens),
        ]
        scores = [score for score in candidates if score is not None]
        if scores:
            scored.append((row_index, max(scores), cell_tokens))
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[1], item[0]))
    if len(scored) > 1 and scored[0][1] == scored[1][1]:
        return None
    return scored[0][0], scored[0][2]


def _cell_column(
    sentences: Sequence[Sequence[_Token]], cell_tokens: Sequence[Sequence[_Token]]
) -> int | None:
    confident = [
        (col, tokens)
        for col, tokens in enumerate(cell_tokens)
        if _best_score(sentences, tokens) is not None
    ]
    if len(confident) == 1 and _is_cell_answer(sentences, confident[0][1]):
        return confident[0][0]
    return None


class TableHighlightService:
    """Derive one row or single numeric cell index for a table citation."""

    def compute(
        self,
        *,
        answer: str,
        headers: Sequence[Any],
        rows: Sequence[Any],
    ) -> tuple[int, int | None] | None:
        """Return ``(row_index, col_index_or_none)`` only for a confident match."""
        labels, normalized = _normalize_table(headers, rows)
        sentences = answer_sentence_tokens(answer)
        if not labels or not normalized or not sentences:
            return None
        ranked = _rank_rows(sentences, normalized)
        if ranked is None:
            return None
        row_index, cell_tokens = ranked
        return row_index, _cell_column(sentences, cell_tokens)


__all__ = ['TableHighlightService']
