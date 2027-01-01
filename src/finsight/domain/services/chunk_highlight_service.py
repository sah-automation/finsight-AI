"""Compute answer-time citation spans relative to a chunk body (pure domain).

The model never writes offsets. Given the generated answer, its citations, and
the retrieved candidate chunks, this service locates the first answer sentence
backed by each cited chunk and returns a UTF-16 span inside that chunk's body
(never inside a header-prefixed embedded text). When no sentence matches, the
whole cited chunk is highlighted so a chunk citation is never ``null``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from finsight.domain.value_objects.chunk_highlight_span import ChunkHighlightSpan

_TOKEN_RE = re.compile(r'\d+(?:[.,]\d+)?|[^\W_]+', re.UNICODE)
_SENTENCE_RE = re.compile(r'(?<=[.!?])\s+|\n+')
_MIN_MATCH_TOKENS = 2
_MIN_DISTINCTIVE_LEN = 5


def _field(item: Any, *names: str) -> Any:
    if isinstance(item, Mapping):
        for name in names:
            value = item.get(name)
            if value is not None and str(value).strip():
                return value
        return None
    for name in names:
        value = getattr(item, name, None)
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


def _body_text(item: Any) -> str:
    text = str(_field(item, 'text', 'content', 'chunk_text', 'body') or '')
    header = str(_field(item, 'context_header', 'contextHeader') or '')
    if header and text.startswith(header):
        return text[len(header) :]
    return text


def _sentences(answer: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_RE.split(answer) if part.strip()]


def _tokens(text: str) -> list[tuple[str, int, int, int]]:
    offsets = _utf16_prefixes(text)
    return [
        (match.group().lower(), offsets[match.start()], offsets[match.end()], match.end())
        for match in _TOKEN_RE.finditer(text)
    ]


def _is_distinctive(tokens: list[str]) -> bool:
    return len(tokens) >= _MIN_MATCH_TOKENS and any(
        token[0].isdigit() or len(token) >= _MIN_DISTINCTIVE_LEN for token in tokens
    )


def _match_span(
    sentence_tokens: list[tuple[str, int, int, int]],
    body_tokens: list[tuple[str, int, int, int]],
    body: str = '',
) -> tuple[int, int] | None:
    best: tuple[int, int] | None = None
    for start in range(len(sentence_tokens)):
        for end in range(start + _MIN_MATCH_TOKENS, len(sentence_tokens) + 1):
            phrase = [token for token, _, _, _ in sentence_tokens[start:end]]
            if not _is_distinctive(phrase):
                continue
            for index in range(len(body_tokens) - len(phrase) + 1):
                if [token for token, _, _, _ in body_tokens[index : index + len(phrase)]] != phrase:
                    continue
                last = body_tokens[index + len(phrase) - 1]
                body_end = last[2]
                char_end = last[3]
                if body and char_end < len(body) and body[char_end] in '.!?':
                    body_end += 1
                span = (body_tokens[index][1], body_end)
                if best is None or span[1] - span[0] > best[1] - best[0]:
                    best = span
    return best


def _first_matching_span(
    sentences: list[str], body: str
) -> tuple[tuple[int, int] | None, str | None]:
    body_tokens = _tokens(body)
    if not body_tokens:
        return None, None
    for sentence in sentences:
        span = _match_span(_tokens(sentence), body_tokens, body)
        if span is not None:
            return span, sentence
    return None, None


class ChunkHighlightService:
    """Derive relative highlight spans for cited chunks without I/O or vendors."""

    def compute(
        self,
        *,
        answer: str,
        citations: Sequence[Any],
        candidates: Sequence[Any],
    ) -> dict[str, ChunkHighlightSpan]:
        """Return one body-relative span per cited chunk id."""
        bodies, children = self._index(candidates)
        sentences = _sentences(answer)
        spans: dict[str, ChunkHighlightSpan] = {}
        for citation in citations:
            chunk_id = str(_field(citation, 'chunk_id', 'chunk') or '')
            if not chunk_id or chunk_id in spans:
                continue
            body = bodies.get(chunk_id, '')
            span = self._locate(sentences, chunk_id, body, bodies, children)
            spans[chunk_id] = ChunkHighlightSpan(
                chunk_id=chunk_id,
                start_char=span[0],
                end_char=span[1],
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
        sentences: list[str],
        chunk_id: str,
        body: str,
        bodies: dict[str, str],
        children: dict[str, list[str]],
    ) -> tuple[int, int]:
        span, _ = _first_matching_span(sentences, body)
        if span is not None:
            return span
        for child_id in children.get(chunk_id, ()):
            child_span, sentence = _first_matching_span(sentences, bodies.get(child_id, ''))
            if child_span is None or sentence is None:
                continue
            phrase = self._sentence_phrase(sentence, bodies.get(child_id, ''), child_span)
            mapped = _match_span(_tokens(phrase), _tokens(body), body) if phrase else None
            if mapped is not None:
                return mapped
        return (0, _utf16_len(body))

    def _sentence_phrase(self, sentence: str, body: str, span: tuple[int, int]) -> str:
        _ = sentence
        return body[span[0] : span[1]]


__all__ = ['ChunkHighlightService']
