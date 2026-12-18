"""Text block entity for structured answers (issue #561)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ._answer_block_citations import citation_dicts

if TYPE_CHECKING:
    from finsight.domain.value_objects.citation import Citation

    from ._answer_block_type import BlockType


@dataclass(frozen=True, slots=True)
class TextBlock:
    """A text block with citations."""

    text: str
    citations: list[Citation] = field(default_factory=list)
    block_type: BlockType = 'text'

    def to_dict(self) -> dict[str, Any]:
        return {
            'block_type': self.block_type,
            'text': self.text,
            'citations': citation_dicts(self.citations),
        }
