"""Extract candidate metrics from free-text figures in reader output."""

from __future__ import annotations

import re
from typing import Any

from ._metric_fields import normalize_metric_name, parse_metric_number

_NUMBER_PATTERN = re.compile(r'(?<![\w.])(-?\(?\d[\d,]*(?:\.\d+)?\)?)(?![\w.])')
_WORD_PATTERN = re.compile(r'[A-Za-z][A-Za-z&/\-]+')
_CONTEXT_LENGTH = 60


def name_from_context(context: str) -> str | None:
    """Find the nearest metric name in the text preceding a figure."""
    words = _WORD_PATTERN.findall(context[-_CONTEXT_LENGTH:])
    for count in range(min(len(words), 4), 0, -1):
        name = normalize_metric_name(' '.join(words[-count:]))
        if name is not None:
            return name
    return None


def extract_text_candidates(text: str, *, default_page: int | None) -> list[dict[str, Any]]:
    """Return named numeric candidates found in free text."""
    if not text:
        return []
    candidates: list[dict[str, Any]] = []
    for match in _NUMBER_PATTERN.finditer(text):
        value = parse_metric_number(match.group(1))
        name = name_from_context(text[max(0, match.start() - _CONTEXT_LENGTH) : match.start()])
        if value is None or name is None:
            continue
        candidates.append(
            {
                'name': name,
                'value': value,
                'period': None,
                'source_page': default_page,
                'source_table': None,
                'caption': None,
            }
        )
    return candidates
