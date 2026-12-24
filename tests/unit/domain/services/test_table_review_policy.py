"""Unit tests for the shared table review policy (item 7)."""

from __future__ import annotations

import pytest

from finsight.core.config import load_config, reset_config
from finsight.domain.services.table_review_policy import TableReviewPolicy


def _policy() -> TableReviewPolicy:
    reset_config()
    return TableReviewPolicy.from_config(load_config('test'))


def test_single_iso_code_in_header_sets_currency_and_clears_price_review() -> None:
    result = _policy().evaluate(
        {
            'headers': ['Product', 'Unit price (USD)', 'Minimum order'],
            'rows': [['Steel rods 10mm', '120.00', '100']],
        }
    )
    assert result['currency'] == 'USD'
    assert result['column_types'] == ['text', 'currency', 'number']
    assert result['needs_review'] is False
    assert result['needs_review_reason'] is None


@pytest.mark.parametrize('header', ['Unit price ($)', 'Unit price (€)', 'Unit price (£)'])
def test_currency_symbols_alone_never_set_currency(header: str) -> None:
    result = _policy().evaluate({'headers': ['Product', header], 'rows': [['Widget', '120.00']]})
    assert result['currency'] is None
    assert result['needs_review'] is True
    assert result['needs_review_reason'] == 'currency_missing'


def test_multiple_iso_codes_in_header_are_ambiguous() -> None:
    result = _policy().evaluate(
        {'headers': ['Unit price (USD)', 'Unit price (EUR)'], 'rows': [['120.00', '110.00']]}
    )
    assert result['currency'] is None
    assert result['needs_review_reason'] == 'currency_missing'


def test_per_unit_and_quantity_columns_never_require_a_scale() -> None:
    result = _policy().evaluate(
        {
            'headers': ['Product', 'Unit price (USD)', 'Quantity', 'Minimum order'],
            'rows': [['Bolts', '0.45', '500', '100']],
        }
    )
    assert result['needs_review'] is False
    assert result['needs_review_reason'] is None


def test_currency_missing_and_units_missing_are_checked_separately() -> None:
    result = _policy().evaluate(
        {'headers': ['Item', 'Unit price', 'Total weight'], 'rows': [['Bolts', '0.45', '12.5']]}
    )
    assert result['currency_missing'] is True
    assert result['units_missing'] is True
    assert result['needs_review'] is True
    assert result['needs_review_reason'] in {'currency_missing', 'units_missing'}


def test_plain_number_column_without_units_flags_units_missing() -> None:
    result = _policy().evaluate({'headers': ['Metric', 'Value'], 'rows': [['Headcount', '120']]})
    assert result['needs_review'] is True
    assert result['needs_review_reason'] == 'units_missing'


def test_missing_config_fails_loudly() -> None:
    with pytest.raises(ValueError, match='table_review'):
        TableReviewPolicy.from_config({})

    with pytest.raises(ValueError, match='unit_price_terms'):
        TableReviewPolicy({'quantity_terms': ['qty'], 'iso_currency_codes': ['USD']})
