"""Deserialize cached answer payloads into domain entities."""

from __future__ import annotations

from typing import Any

from finsight.domain.entities.answer import Answer


def _deserialize_answer(value: object) -> object:
    """Rebuild an Answer entity from its cached dict representation.

    Non-answer cached values are returned unchanged for backward compatibility.
    """
    if not isinstance(value, dict):
        return value
    if 'answer' not in value and 'question' not in value:
        return value
    try:
        return Answer.from_dict(value)
    except (TypeError, ValueError):
        return value
