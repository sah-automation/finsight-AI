"""Drop retrieval candidates below the evidence gate's relevance floor."""

from __future__ import annotations

from typing import Any

from finsight.core.config import Config

_RERANK_SCORE_KEYS = ('rerank_score', 'rerank', 'relevance_score', 'score')
_SEARCH_SCORE_KEYS = ('search_score', 'search', 'similarity', 'score', 'value')


def _value(candidate: Any, name: str) -> Any:
    if isinstance(candidate, dict):
        return candidate.get(name)
    return getattr(candidate, name, None)


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip().replace(',', ''))
    except ValueError:
        return None


def _score(candidate: Any, *, reranker_available: bool) -> float | None:
    keys = _RERANK_SCORE_KEYS if reranker_available else _SEARCH_SCORE_KEYS
    for name in keys:
        value = _value(candidate, name)
        if value is not None:
            return _number(value)
    return None


def _config_value(source: Any, name: str) -> Any:
    if source is None:
        return None
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


class CitationRelevanceFloor:
    """Apply the evidence threshold as the floor for shown citations."""

    def __init__(self, config: Config) -> None:
        self._config = config

    def _threshold(self, *, reranker_available: bool) -> float:
        name = 'evidence_min_score' if reranker_available else 'evidence_min_search_score'
        retrieval = _config_value(self._config, 'retrieval')
        value = _config_value(retrieval, name)
        if value is None:
            value = _config_value(self._config, name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return 0.0

    def apply(self, candidates: list[Any], *, reranker_available: bool) -> tuple[list[Any], int]:
        """Return kept candidates and the count dropped below the floor."""
        threshold = self._threshold(reranker_available=reranker_available)
        kept: list[Any] = []
        dropped = 0
        for candidate in candidates:
            score = _score(candidate, reranker_available=reranker_available)
            if score is not None and score < threshold:
                dropped += 1
                continue
            kept.append(candidate)
        return kept, dropped
