"""Compute answer-time citation spans relative to a chunk body (pure domain).

The model never writes offsets. Given the generated answer, its citations, and
the retrieved candidate chunks, this service scores body sentences/lines by how
specifically they back the answer and returns a UTF-16 span inside that chunk's
body (never inside a header-prefixed embedded text). When no sentence matches
confidently, no span is returned so the viewer never invents a highlight.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from finsight.domain.value_objects.chunk_highlight_span import ChunkHighlightSpan

_TOKEN_RE = re.compile(r'\d+(?:[.,]\d+)?|[^\W_]+', re.UNICODE)
_SENTENCE_RE = re.compile(r'(?<=[.!?])\s+')
_CITATION_MARKER_RE = re.compile(r'\[\d+\]')
_STOPWORDS = frozenset(
    {
        'about',
        'after',
        'against',
        'also',
        'because',
        'between',
        'during',
        'each',
        'from',
        'given',
        'that',
        'their',
        'there',
        'these',
        'this',
        'those',
        'under',
        'which',
        'with',
        'within',
    }
)
_MIN_MATCH_WEIGHT = 2.0
_MIN_COVERAGE = 0.35
_NUMERIC_WEIGHT = 3.0
_LONG_WORD_WEIGHT = 1.0
_SHORT_WORD_WEIGHT = 0.5
_UNMATCHED_PENALTY = 0.3


def _field(item: Any, *names: str) -> Any:
    for name in names:
        value = item.get(name) if isinstance(item, Mapping) else getattr(item, name, None)
        if value is not None and str(value).strip():
            return value
    return None


def _utf16_len(text: str) -> int:
    return len(text.encode('utf-16-le')) // 2


def _utf16_prefixes(text: str) -> list[int]:
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + (2 if ord(char) > 0xFFFF else 1))
    return offsets


def _strip_header(text: str, header: str) -> str:
    """Remove a header prefix while preserving raw offsets in the body."""
    if not header:
        return text
    if text.startswith(header):
        return text[len(header) :]
    normalized_header = header.replace('\r\n', '\n').replace('\r', '\n')
    consumed = 0
    header_index = 0
    while header_index < len(normalized_header) and consumed < len(text):
        char = text[consumed]
        step = 2 if char == '\r' and consumed + 1 < len(text) and text[consumed + 1] == '\n' else 1
        if ('\n' if step == 2 else char) != normalized_header[header_index]:
            return text
        consumed += step
        header_index += 1
    return text[consumed:] if header_index == len(normalized_header) else text


def _body_text(item: Any) -> str:
    text = str(_field(item, 'text', 'content', 'chunk_text', 'body') or '')
    header = str(_field(item, 'context_header', 'contextHeader') or '')
    return _strip_header(text, header)


def _sentences(answer: str) -> list[str]:
    cleaned = _CITATION_MARKER_RE.sub(' ', answer)
    return [part.strip() for part in _SENTENCE_RE.split(cleaned) if part.strip()]


def _weight(token: str) -> float:
    if token[0].isdigit():
        return _NUMERIC_WEIGHT
    if token in _STOPWORDS or not token[0].isalnum():
        return 0.0
    if len(token) >= 5:
        return _LONG_WORD_WEIGHT
    return _SHORT_WORD_WEIGHT if len(token) >= 3 else 0.0


def _tokens(text: str) -> list[tuple[str, int, int, float]]:
    return [
        (match.group().lower(), match.start(), match.end(), _weight(match.group().lower()))
        for match in _TOKEN_RE.finditer(text)
    ]


def _segments(body: str) -> list[tuple[str, int, int]]:
    """Candidate body spans: whole lines plus sentences within each line."""
    segments: list[tuple[str, int, int]] = []
    position = 0
    for raw_line in body.splitlines(keepends=True):
        line = raw_line.rstrip('\r\n')
        bounds: list[tuple[int, int]] = [(0, len(line))]
        cursor = 0
        for match in _SENTENCE_RE.finditer(line):
            bounds.append((cursor, match.start()))
            cursor = match.end()
        bounds.append((cursor, len(line)))
        for part_start, part_end in bounds:
            piece = line[part_start:part_end]
            start = part_start + (len(piece) - len(piece.lstrip()))
            end = part_end - (len(piece) - len(piece.rstrip()))
            # Drop leading bullets, symbols and unmatchable prefixes.
            for match in _TOKEN_RE.finditer(line[start:end]):
                if _weight(match.group().lower()) > 0:
                    start += match.start()
                    break
            else:
                continue
            if end > start:
                segments.append((line[start:end], position + start, position + end))
        position += len(raw_line)
    return segments


def _score(
    answer_weights: Mapping[str, float],
    segment_tokens: list[tuple[str, int, int, float]],
    answer_has_number: bool,
) -> float | None:
    """Score one body segment against one answer sentence, or None if too weak."""
    segment_counts = Counter(token for token, _, _, weight in segment_tokens if weight > 0)
    matched_weight = 0.0
    matched_numeric = 0.0
    matched_long_words = 0
    for token, weight in answer_weights.items():
        count = segment_counts.get(token, 0)
        if count <= 0:
            continue
        matched_weight += weight * count
        if weight >= _NUMERIC_WEIGHT:
            matched_numeric += weight
        elif weight >= _LONG_WORD_WEIGHT:
            matched_long_words += 1
    if matched_weight < _MIN_MATCH_WEIGHT:
        return None
    if not (matched_numeric >= _NUMERIC_WEIGHT or matched_long_words >= 2):
        return None
    if (
        sum(answer_weights.values()) > 0
        and matched_weight / sum(answer_weights.values()) < _MIN_COVERAGE
    ):
        return None
    if answer_has_number and matched_numeric == 0:
        return None
    unmatched_weight = sum(
        weight
        for token, _, _, weight in segment_tokens
        if weight > 0 and token not in answer_weights
    )
    extra_number = any(
        weight >= _NUMERIC_WEIGHT and token not in answer_weights
        for token, _, _, weight in segment_tokens
    )
    return matched_weight - _UNMATCHED_PENALTY * unmatched_weight - (0.5 if extra_number else 0.0)


def _best_span(
    segments: list[tuple[str, int, int]], sentence_tokens: list[list[tuple[str, int, int, float]]]
) -> tuple[int, int] | None:
    best_score = 0.0
    best_span: tuple[int, int] | None = None
    for segment_text, start, end in segments:
        segment_tokens = _tokens(segment_text)
        if not segment_tokens:
            continue
        for tokens in sentence_tokens:
            answer_weights = Counter(token for token, _, _, weight in tokens if weight > 0)
            has_number = any(weight >= _NUMERIC_WEIGHT for weight in answer_weights.values())
            score = _score(answer_weights, segment_tokens, has_number)
            if score is None:
                continue
            if score > best_score or (
                score == best_score
                and best_span is not None
                and (end - start) < (best_span[1] - best_span[0])
            ):
                best_score = score
                best_span = (start, end)
    return best_span


class ChunkHighlightService:
    """Derive precise relative highlight spans for cited chunks without I/O or vendors."""

    def compute(
        self,
        *,
        answer: str,
        citations: Sequence[Any],
        candidates: Sequence[Any],
    ) -> dict[str, ChunkHighlightSpan]:
        """Return one body-relative UTF-16 span per confidently matched cited chunk."""
        bodies, children = self._index(candidates)
        sentence_tokens = [_tokens(sentence) for sentence in _sentences(answer)]
        spans: dict[str, ChunkHighlightSpan] = {}
        for citation in citations:
            chunk_id = str(_field(citation, 'chunk_id', 'chunk') or '')
            if not chunk_id or chunk_id in spans:
                continue
            body = bodies.get(chunk_id, '')
            span = self._locate(sentence_tokens, chunk_id, body, bodies, children)
            if span is None:
                continue
            prefixes = _utf16_prefixes(body)
            spans[chunk_id] = ChunkHighlightSpan(
                chunk_id=chunk_id, start_char=prefixes[span[0]], end_char=prefixes[span[1]]
            )
        return spans

    def _index(self, candidates: Sequence[Any]) -> tuple[dict[str, str], dict[str, list[str]]]:
        bodies: dict[str, str] = {}
        children: dict[str, list[str]] = {}
        for item in candidates:
            chunk_id = str(_field(item, 'chunk_id', 'chunk') or '')
            if not chunk_id:
                continue
            bodies[chunk_id] = _body_text(item)
            parent = str(_field(item, 'parent_chunk_id', 'parent_id') or '')
            if parent:
                children.setdefault(parent, []).append(chunk_id)
        return bodies, children

    def _locate(
        self,
        sentence_tokens: list[list[tuple[str, int, int, float]]],
        chunk_id: str,
        body: str,
        bodies: dict[str, str],
        children: dict[str, list[str]],
    ) -> tuple[int, int] | None:
        direct = _best_span(_segments(body), sentence_tokens)
        if direct is not None:
            return direct
        for child_id in children.get(chunk_id, ()):
            child_body = bodies.get(child_id, '')
            child_span = _best_span(_segments(child_body), sentence_tokens)
            if child_span is None:
                continue
            phrase = child_body[child_span[0] : child_span[1]]
            mapped = _best_span(_segments(body), [_tokens(phrase)])
            if mapped is not None:
                return mapped
        return None


def tokenize(text: str) -> list[tuple[str, int, int, float]]:
    """Return weighted tokens for a text segment using the shared scoring weights."""
    return _tokens(text)


def answer_sentence_tokens(answer: str) -> list[list[tuple[str, int, int, float]]]:
    """Return weighted tokens per answer sentence."""
    return [_tokens(part) for part in _sentences(answer)]


def score_segment(
    answer_tokens: Sequence[tuple[str, int, int, float]],
    segment_tokens: Sequence[tuple[str, int, int, float]],
) -> float | None:
    """Score a segment against weighted answer tokens, or None if too weak."""
    weights: dict[str, float] = {}
    for token, _, _, weight in answer_tokens:
        if weight > 0:
            weights[token] = weights.get(token, 0.0) + weight
    return _score(
        weights, list(segment_tokens), any(w >= _NUMERIC_WEIGHT for w in weights.values())
    )


__all__ = [
    '_LONG_WORD_WEIGHT',
    '_MIN_COVERAGE',
    '_MIN_MATCH_WEIGHT',
    '_NUMERIC_WEIGHT',
    'ChunkHighlightService',
    'answer_sentence_tokens',
    'score_segment',
    'tokenize',
]
