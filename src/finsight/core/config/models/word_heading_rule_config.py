"""Config-driven Word bold/numbered heading detection rule."""

from __future__ import annotations

import re

from pydantic import Field, field_validator

from .strict_base_model import StrictBaseModel


class WordHeadingRuleConfig(StrictBaseModel):
    """Vocabulary and thresholds for numbered/bold Word headings."""

    max_words: int = Field(default=8, ge=1, le=30)
    numbering_pattern: str = r'^(\d+(?:\.\d+)*)\.?\s+'
    bold_only: bool = True
    no_trailing_full_stop: bool = True

    @field_validator('numbering_pattern')
    @classmethod
    def validate_numbering_pattern(cls, value: str) -> str:
        if not value or not value.startswith('^') or '(' not in value:
            raise ValueError(
                'word_heading_rule.numbering_pattern must be anchored with a capture group'
            )
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f'invalid word_heading_rule.numbering_pattern: {exc}') from exc
        return value
