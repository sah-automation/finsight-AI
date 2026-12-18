"""Field-level rules for turning extracted figures into KPI-ready metrics."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

# Canonical names used by the KPI computation service and its input aliases.
_METRIC_ALIASES: dict[str, str] = {}
_CANONICAL_NAMES = (
    'revenue',
    'gross_margin',
    'net_margin',
    'operating_expenses',
    'cash_flow',
    'burn_rate',
    'runway',
    'dso',
    'dpo',
    'budget_vs_actual',
    'cogs',
    'accounts_receivable',
    'accounts_payable',
    'cash',
    'net_income',
)
_ALIASES: dict[str, tuple[str, ...]] = {
    'revenue': ('total revenue', 'sales', 'net sales'),
    'gross_margin': ('gross profit margin',),
    'net_margin': ('net profit margin',),
    'operating_expenses': ('opex', 'total operating expenses'),
    'cash_flow': ('net cash flow', 'operating cash flow'),
    'dso': ('days sales outstanding',),
    'dpo': ('days payable outstanding',),
    'budget_vs_actual': ('budget vs actual', 'variance'),
    'cogs': ('cost of goods sold', 'cost of sales'),
    'accounts_receivable': ('receivables', 'ar'),
    'accounts_payable': ('payables', 'ap'),
    'cash': ('cash balance', 'cash on hand'),
    'net_income': ('net profit',),
}
for _canonical in _CANONICAL_NAMES:
    _METRIC_ALIASES[_canonical] = _canonical
    for _alias in _ALIASES.get(_canonical, ()):  # noqa: PLR1704
        _METRIC_ALIASES[re.sub(r'[^0-9a-z]+', '_', _alias)] = _canonical

_PERIOD_PATTERNS = (
    (re.compile(r'^(\d{4})[-_/ ]?Q([1-4])$', re.I), 'quarter_after_year'),
    (re.compile(r'^Q([1-4])[-_/ ]?(\d{4})$', re.I), 'quarter_before_year'),
    (re.compile(r'^(\d{4})[-_/ ]?(\d{2})$', re.I), 'month'),
    (re.compile(r'^\d{4}$'), 'year'),
    (re.compile(r'^FY\d{4}$', re.I), 'label'),
)
_UNITS_PATTERN = re.compile(
    r'\b(in|units?|amounts?\s+in)\s+(thousands|millions|billions|percent)\b', re.I
)
_CURRENCY_CODE_PATTERN = re.compile(r'\b(USD|EUR|GBP|CAD|AUD|INR|JPY)\b')
_CURRENCY_SYMBOLS = {'$': 'USD', '€': 'EUR', '£': 'GBP', '¥': 'JPY'}
_NUMBER_PATTERN = re.compile(r'\d[\d,]*(?:\.\d+)?')


def code_name(value: Any) -> str | None:
    """Return a lower-case underscore form of a label, or ``None`` when empty."""
    if value is None:
        return None
    normalized = re.sub(r'[^0-9a-z]+', '_', str(value).strip().lower()).strip('_')
    return normalized or None


def normalize_metric_name(value: Any) -> str | None:
    """Map a row/caption label onto the name expected by KPI matching."""
    normalized = code_name(value)
    if normalized is None:
        return None
    return _METRIC_ALIASES.get(normalized, normalized)


def normalize_period(value: Any, *, fallback: str | None = None) -> str | None:
    """Normalize a source period label without guessing a period from other data."""
    if value is None:
        return fallback
    text = str(value).strip()
    for pattern, kind in _PERIOD_PATTERNS:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        if kind == 'quarter_after_year':
            return f'{match.group(1)}-Q{match.group(2).upper()}'
        if kind == 'quarter_before_year':
            return f'{match.group(2)}-Q{match.group(1).upper()}'
        if kind == 'month':
            return f'{match.group(1)}-{match.group(2)}'
        return text.upper() if kind == 'label' else text
    return text if text and len(text) <= 32 and any(char.isdigit() for char in text) else fallback


def parse_metric_number(value: Any) -> Decimal | None:
    """Parse an extracted figure as an exact Decimal, rejecting non-numbers."""
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    text = str(value).strip()
    negative = text.startswith('(') and text.endswith(')')
    if negative:
        text = text[1:-1].strip()
    match = _NUMBER_PATTERN.fullmatch(text.replace(',', ''))
    if match is None:
        return None
    try:
        number = Decimal(match.group(0))
    except InvalidOperation:
        return None
    return -number if negative else number


def infer_units(text: str | None) -> str | None:
    """Derive a declared scale from a table caption; never guess omitted units."""
    if not text:
        return None
    match = _UNITS_PATTERN.search(text)
    return match.group(2).lower() if match else None


def infer_currency(text: str | None) -> str | None:
    """Derive a declared currency from an ISO code or currency symbol."""
    if not text:
        return None
    code = _CURRENCY_CODE_PATTERN.search(text.upper())
    if code is not None:
        return code.group(1)
    return next(
        (currency for symbol, currency in _CURRENCY_SYMBOLS.items() if symbol in text), None
    )
