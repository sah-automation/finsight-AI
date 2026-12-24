"""Table review config: header terms and ISO currency codes (item 7).

The review rule itself lives in ``finsight.domain.services.table_review_policy``.
This section only supplies the words and codes that rule is allowed to use, so
no header wording or currency inference is hard-coded in application code.
"""

from __future__ import annotations

from pydantic import field_validator

from .strict_base_model import StrictBaseModel

_ISO_CODE_LEN = 3


class TableReviewConfig(StrictBaseModel):
    """Words and ISO codes shared by ingestion and the source viewer."""

    # Header words that mean a per-unit price column.
    unit_price_terms: list[str]
    # Header words that mean a quantity/count column (never needs a scale).
    quantity_terms: list[str]
    # ISO 4217 codes recognised when they appear alone in a header.
    iso_currency_codes: list[str]

    @field_validator('unit_price_terms', 'quantity_terms')
    @classmethod
    def validate_terms(cls, value: list[str]) -> list[str]:
        normalised = [item.strip().lower() for item in value if item.strip()]
        if not normalised:
            raise ValueError('review terms must be a non-empty list')
        if len(normalised) != len(set(normalised)):
            raise ValueError('review terms must be unique')
        return normalised

    @field_validator('iso_currency_codes')
    @classmethod
    def validate_iso_currency_codes(cls, value: list[str]) -> list[str]:
        codes = [item.strip().upper() for item in value if item.strip()]
        if not codes:
            raise ValueError('iso_currency_codes must be a non-empty list')
        if any(len(code) != _ISO_CODE_LEN or not code.isalpha() for code in codes):
            raise ValueError('iso_currency_codes must contain only 3-letter codes')
        if len(codes) != len(set(codes)):
            raise ValueError('iso_currency_codes must be unique')
        return codes
