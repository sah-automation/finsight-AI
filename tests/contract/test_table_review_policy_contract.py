"""Contract: ingestion and source viewer use one table review rule (item 7)."""

from __future__ import annotations

from typing import Any

from finsight.domain.services.table_review_policy import TableReviewPolicy

from finsight.application.source_viewer._result import build_source_viewer_result
from finsight.application.source_viewer.source_viewer_context import SourceViewerContext
from finsight.core.config import load_config, reset_config
from finsight.domain.services.document_table_normalizer import normalize_reader_tables

SECRET = 'secret-key-1234567890-abcdefghijklmnopqrstuvwxyz'  # pragma: allowlist secret


def _policy() -> TableReviewPolicy:
    reset_config()
    return TableReviewPolicy.from_config(load_config('test'))


def test_ingestion_and_viewer_agree_on_saved_table_review() -> None:
    policy = _policy()
    raw = {
        'table_id': 'table-1',
        'headers': ['Product', 'Unit price (USD)', 'Minimum order'],
        'rows': [['Steel rods 10mm', '120.00', '100']],
        'metadata': {'title': '2. Pricing'},
    }
    saved = normalize_reader_tables(
        {'tables': [raw]},
        company_id='co1',
        document_id='d1',
        version_id='v1',
        review_policy=policy,
    )
    assert len(saved) == 1
    assert saved[0].needs_review is False
    assert saved[0].payload['currency'] == 'USD'
    assert saved[0].payload['needs_review_reason'] is None

    ctx = SourceViewerContext(
        company_id='co1',
        document_id='d1',
        version_id='v1',
        text='',
        tables=[saved[0].payload],
        max_table_rows=200,
        review_policy=policy,
    )
    result = build_source_viewer_result(ctx, 'success', {'document_id': 'd1'}).to_dict()
    assert result['needs_review'] is False
    table = result['tables'][0]
    assert table['needs_review'] is False
    assert table['needs_review_reason'] is None
    assert table['currency'] == 'USD'
    assert table['title'] == '2. Pricing'
    assert table['sheet_name'] is None


def test_ingestion_and_viewer_agree_on_currency_missing() -> None:
    policy = _policy()
    raw: dict[str, Any] = {
        'table_id': 'table-1',
        'headers': ['Product', 'Unit price'],
        'rows': [['Widget', '120.00']],
    }
    saved = normalize_reader_tables({'tables': [raw]}, review_policy=policy)
    ctx = SourceViewerContext(
        text='',
        tables=[saved[0].payload],
        max_table_rows=200,
        review_policy=policy,
    )
    result = build_source_viewer_result(ctx, 'success', {'document_id': 'd1'}).to_dict()
    assert saved[0].needs_review is True
    assert saved[0].payload['needs_review_reason'] == 'currency_missing'
    assert result['tables'][0]['needs_review_reason'] == 'currency_missing'
