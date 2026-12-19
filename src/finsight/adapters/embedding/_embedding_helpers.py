"""Embedding adapter helpers."""

from __future__ import annotations

import ast
import contextlib
import json
import logging
import re
from typing import Any

_LOGGER = logging.getLogger(__name__)


def _resolve_config(*args: Any, **kwargs: Any) -> Any:
    for arg in args:
        if arg is None:
            continue
        if hasattr(arg, 'switches') or hasattr(arg, 'llm') or hasattr(arg, 'app'):
            return arg
    for key in ('config', 'settings', 'configuration', 'app_config', 'ctx', 'context'):
        value = kwargs.get(key)
        if value is not None:
            return value
    for key in ('container', 'composition', 'root', 'app'):
        container = kwargs.get(key)
        if container is not None:
            config = getattr(container, 'config', None)
            if config is not None:
                return config
    return kwargs.get('embedding_config') or kwargs.get('model_config')


def _first(kwargs: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if kwargs.get(name) is not None:
            return kwargs.get(name)
    return default


def _as_texts(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    if isinstance(value, dict):
        for key in ('texts', 'inputs', 'input', 'data', 'values'):
            if value.get(key) is not None:
                return _as_texts(value.get(key))
        return [str(value)]
    return [str(value)]


def _try_tolist(result: Any) -> list[list[float]] | None:
    """Try to extract vectors via tolist() method."""
    if not hasattr(result, 'tolist'):
        return None
    with contextlib.suppress(Exception):
        return _extract_vectors(result.tolist())
    return None


def _try_model_dump(result: Any) -> list[list[float]] | None:
    """Try to extract vectors from pydantic model_dump()."""
    if not hasattr(result, 'model_dump'):
        return None
    with contextlib.suppress(Exception):
        dumped = result.model_dump()
        if isinstance(dumped, dict):
            return _extract_vectors(dumped)
    return None


def _extract_from_dict(result: dict[str, Any]) -> list[list[float]] | None:
    """Extract vectors from dict response."""
    # Check known keys
    for key in ('data', 'embeddings', 'results', 'body', 'output', 'predictions'):
        value = result.get(key)
        if value is not None:
            extracted = _extract_vectors(value)
            if extracted:
                return extracted
    # Single embedding at top level
    if 'embedding' in result:
        return [list(result['embedding'])]
    # Fallback: recursively search all dict values
    for value in result.values():
        extracted = _extract_vectors(value)
        if extracted:
            return extracted
    return None


def _extract_from_list(result: list[Any] | tuple[Any, ...]) -> list[list[float]] | None:
    """Extract vectors from list/tuple response."""
    if not result:
        return []
    if isinstance(result[0], (int, float)):
        return [list(result)]
    vectors: list[list[float]] = []
    for item in result:
        if isinstance(item, (list, tuple)):
            vectors.append([float(x) for x in item])
        elif isinstance(item, dict):
            emb = item.get('embedding', item.get('vector', item.get('values')))
            if emb is not None:
                vectors.append([float(x) for x in emb])
        elif hasattr(item, 'embedding'):
            vectors.append([float(x) for x in item.embedding])
        else:
            tolist_result = _try_tolist(item)
            if tolist_result:
                vectors.extend(tolist_result)
            else:
                vectors.append([float(x) for x in item])
    return vectors


def _extract_from_object_attrs(result: Any) -> list[list[float]] | None:
    """Extract vectors from object attributes."""
    for attr in ('data', 'embeddings', 'results', 'body', 'output', 'predictions'):
        value = getattr(result, attr, None)
        if value is not None:
            extracted = _extract_vectors(value)
            if extracted:
                return extracted
    value = getattr(result, 'embedding', None)
    if value is not None:
        return _extract_vectors(value)
    return None


def _extract_from_dict_like(result: Any) -> list[list[float]] | None:
    """Extract vectors from dict-like object (has .items())."""
    if not hasattr(result, 'items'):
        return None
    with contextlib.suppress(Exception):
        for value in result.values():
            extracted = _extract_vectors(value)
            if extracted:
                return extracted
    return None


def _extract_from_vars(result: Any) -> list[list[float]] | None:
    """Extract vectors from object's __dict__."""
    if not hasattr(result, '__dict__'):
        return None
    with contextlib.suppress(Exception):
        for value in vars(result).values():
            extracted = _extract_vectors(value)
            if extracted:
                return extracted
    return None


def _regex_fallback(result: Any) -> list[list[float]] | None:
    """Regex fallback: search for float arrays in string representation."""
    s = str(result)
    # Match patterns like [0.1, 0.2] or [[0.1, 0.2], [0.3, 0.4]]
    pattern = r'\[(?:\s*[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?\s*,?\s*)+\]'
    matches = re.findall(pattern, s)
    if not matches:
        return None
    vectors = []
    for match in matches:
        with contextlib.suppress(Exception):
            parsed = ast.literal_eval(match)
            if isinstance(parsed, list):
                if parsed and isinstance(parsed[0], (int, float)):
                    vectors.append([float(x) for x in parsed])
                elif parsed and isinstance(parsed[0], list):
                    for sublist in parsed:
                        if sublist and isinstance(sublist[0], (int, float)):
                            vectors.append([float(x) for x in sublist])
    return vectors if vectors else None


def _json_fallback(result: Any) -> list[list[float]] | None:
    """JSON serialization fallback."""
    with contextlib.suppress(Exception):
        serialized = json.dumps(result, default=str)
        parsed = json.loads(serialized)
        return _extract_vectors(parsed)
    return None


def _extract_vectors(result: Any) -> list[list[float]]:
    """Extract embedding vectors from various provider response formats.

    Handles OpenAI, Bedrock, Cohere, Gemini, and generic formats.
    """
    if result is None:
        return []

    # Try direct extraction methods
    for extractor in (
        _try_tolist,
        _regex_fallback,
        _try_tolist,  # retry after regex
        _try_model_dump,
        _extract_from_dict if isinstance(result, dict) else lambda _: None,
        _extract_from_list if isinstance(result, (list, tuple)) else lambda _: None,
        _extract_from_object_attrs,
        _extract_from_dict_like,
        _extract_from_vars,
        _json_fallback,
    ):
        extracted = extractor(result)
        if extracted:
            return extracted

    raise TypeError('Unable to extract embeddings from result')
