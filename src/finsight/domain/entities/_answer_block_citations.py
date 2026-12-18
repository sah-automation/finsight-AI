"""Shared citation serialization for answer block entities."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

    from finsight.domain.value_objects.citation import Citation


def citation_dicts(citations: Sequence[Citation] | None) -> list[Any]:
    """Serialize citations to JSON-compatible dictionaries."""
    return [c.to_dict() if hasattr(c, 'to_dict') else str(c) for c in (citations or [])]
