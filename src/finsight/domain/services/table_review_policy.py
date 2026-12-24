"""Shared, pure domain rule for table review flags (item 7).

Ingestion and the source viewer must agree on whether a table needs review.
All header terms and ISO currency codes come from config (no hard-coded
words or silent defaults); this service contains only the rule itself.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

_CURRENCY_MARKS = ('$', '€', '£', '₹', '¥')
_RAW_REASONS = frozenset({'low_confidence', 'table_ambiguous'})
_WORD = re.compile(r'[A-Za-z0-9]+')


def _config_list(source: Any, name: str) -> tuple[str, ...]:
    value = getattr(source, name, None)
    if value is None and isinstance(source, Mapping):
        value = source.get(name)
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f'table_review.{name} must be a non-empty list')
    items = tuple(str(item).strip().lower() for item in value if str(item).strip())
    if not items:
        raise ValueError(f'table_review.{name} must be a non-empty list')
    return items


def _normalise(text: object) -> str:
    return ' '.join(_WORD.findall(str(text or '').lower()))


def _decimal_of(value: str) -> Decimal | None:
    cleaned = value.strip().replace(',', '')
    for mark in _CURRENCY_MARKS:
        cleaned = cleaned.replace(mark, '')
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


class TableReviewPolicy:
    """Resolve currency, units, column types and review reasons from config."""

    def __init__(self, terms: Any) -> None:
        if terms is None:
            raise ValueError('table_review config must be configured')
        self.unit_price_terms = _config_list(terms, 'unit_price_terms')
        self.quantity_terms = _config_list(terms, 'quantity_terms')
        iso = _config_list(terms, 'iso_currency_codes')
        self.iso_currency_codes = frozenset(code.upper() for code in iso)

    @classmethod
    def from_config(cls, config: Any) -> TableReviewPolicy:
        """Build the policy from the single config module (fail loudly if missing)."""
        section = getattr(config, 'table_review', None)
        if section is None and isinstance(config, Mapping):
            section = config.get('table_review')
        return cls(section)

    def _has_term(self, header: str, terms: tuple[str, ...]) -> bool:
        normalised = f' {_normalise(header)} '
        return any(f' {term} ' in normalised for term in terms)

    def _header_iso_codes(self, headers: Sequence[str]) -> list[str]:
        found: list[str] = []
        for header in headers:
            for token in _WORD.findall(str(header or '')):
                code = token.upper()
                if code in self.iso_currency_codes and code not in found:
                    found.append(code)
        return found

    def _resolve_currency(self, headers: Sequence[str], currency: object) -> str | None:
        explicit = str(currency).strip().upper() if currency is not None else ''
        if explicit in self.iso_currency_codes:
            return explicit
        codes = self._header_iso_codes(headers)
        if len(codes) == 1:
            return codes[0]
        # Symbols ("$", "€", "£") and multiple ISO codes never infer a currency.
        return None

    def _infer_column_types(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[object]],
        currency: str | None,
    ) -> list[str]:
        types: list[str] = []
        width = max([len(headers)] + [len(row) for row in rows]) if (headers or rows) else 0
        for index in range(width):
            header = str(headers[index]) if index < len(headers) else ''
            values = [
                str(row[index]).strip()
                for row in rows
                if index < len(row) and str(row[index]).strip()
            ]
            if not values:
                types.append('text')
                continue
            if all(value.endswith('%') and _decimal_of(value[:-1]) is not None for value in values):
                types.append('percent')
            elif self._has_term(header, self.unit_price_terms) or any(
                any(mark in value for mark in _CURRENCY_MARKS) for value in values
            ):
                # A per-unit price column or a currency-marked value is a currency column.
                # A resolved table currency alone never types every column as currency.
                types.append('currency')
            elif all(_decimal_of(value) is not None for value in values):
                types.append('number')
            elif all(
                len(value) >= 10 and value[4:5] == '-' and value[7:8] == '-' for value in values
            ):
                types.append('date')
            else:
                types.append('text')
        return types

    def _review_reasons(
        self,
        headers: Sequence[str],
        types: Sequence[str],
        currency: str | None,
        units: str | None,
    ) -> tuple[bool, bool, list[str]]:
        currency_missing = 'currency' in types and currency is None
        terms = (*self.unit_price_terms, *self.quantity_terms)
        units_missing = units is None and any(
            col_type == 'number'
            and not self._has_term(headers[index] if index < len(headers) else '', terms)
            for index, col_type in enumerate(types)
        )
        reasons: list[str] = []
        if currency_missing:
            reasons.append('currency_missing')
        if units_missing:
            reasons.append('units_missing')
        return currency_missing, units_missing, reasons

    def _resolve_types(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[object]],
        currency: str | None,
        column_types: Sequence[str] | None,
    ) -> list[str]:
        if column_types is not None:
            return [str(item) for item in column_types]
        return self._infer_column_types(headers, rows, currency)

    @staticmethod
    def _result(
        *,
        currency: str | None,
        units: str | None,
        types: list[str],
        cur_missing: bool,
        units_missing: bool,
        reasons: list[str],
        raw_needs_review: bool,
        raw_reason: object,
    ) -> dict[str, Any]:
        reason: str | None = reasons[0] if reasons else None
        if reason is None and raw_reason is not None and str(raw_reason) in _RAW_REASONS:
            reason = str(raw_reason)
        return {
            'currency': currency,
            'units': units,
            'column_types': types,
            'currency_missing': cur_missing,
            'units_missing': units_missing,
            'reasons': reasons,
            'needs_review': bool(raw_needs_review) or reason is not None,
            'needs_review_reason': reason,
        }

    def evaluate(self, table: Mapping[str, Any]) -> dict[str, Any]:
        """Return currency, units, column types and the single review reason."""
        if 'headers' not in table:
            raise ValueError('table_review.evaluate requires headers')
        headers = [str(header) for header in table['headers']]
        rows = [list(row) for row in (table.get('rows') or ())]
        currency = self._resolve_currency(headers, table.get('currency'))
        units = (str(table['units']).strip() or None) if table.get('units') is not None else None
        types = self._resolve_types(headers, rows, currency, table.get('column_types'))
        cur_miss, units_miss, reasons = self._review_reasons(headers, types, currency, units)
        return self._result(
            currency=currency,
            units=units,
            types=types,
            cur_missing=cur_miss,
            units_missing=units_miss,
            reasons=reasons,
            raw_needs_review=bool(table.get('needs_review')),
            raw_reason=table.get('needs_review_reason'),
        )


__all__ = ['TableReviewPolicy']
