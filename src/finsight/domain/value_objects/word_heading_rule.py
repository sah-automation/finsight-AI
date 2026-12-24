"""Config-driven rule for detecting numbered/bold Word headings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_MAX_HEADING_LEVEL = 3


@dataclass(frozen=True)
class WordHeadingRule:
    """Infer heading level from short, bold, numbered paragraphs.

    All vocabulary and thresholds come from config; no wording or pattern is
    hard-coded in the domain service. Returns ``None`` when a paragraph does
    not satisfy the rule (so styled headings remain the primary signal).
    """

    max_words: int
    numbering_pattern: str
    bold_only: bool
    no_trailing_full_stop: bool

    @classmethod
    def from_config(cls, config: Any) -> WordHeadingRule | None:
        """Build from ``config.word_heading_rule``; fail loudly if malformed."""
        rule = getattr(config, 'word_heading_rule', None)
        if rule is None and isinstance(config, dict):
            rule = config.get('word_heading_rule')
        if rule is None:
            return None
        return cls(
            max_words=int(rule['max_words'] if isinstance(rule, dict) else rule.max_words),
            numbering_pattern=str(
                rule['numbering_pattern'] if isinstance(rule, dict) else rule.numbering_pattern
            ),
            bold_only=bool(rule['bold_only'] if isinstance(rule, dict) else rule.bold_only),
            no_trailing_full_stop=bool(
                rule['no_trailing_full_stop']
                if isinstance(rule, dict)
                else rule.no_trailing_full_stop
            ),
        )

    def level_for(self, text: str, *, is_bold: bool) -> int | None:
        stripped = text.strip()
        eligible = bool(stripped)
        if self.bold_only:
            eligible = eligible and is_bold
        if self.no_trailing_full_stop:
            eligible = eligible and not stripped.endswith('.')
        eligible = eligible and len(stripped.split()) <= self.max_words
        match = re.match(self.numbering_pattern, stripped) if eligible else None
        if match is None:
            return None
        level = match.group(1).count('.') + 1
        return level if 1 <= level <= _MAX_HEADING_LEVEL else None


__all__ = ['WordHeadingRule']
