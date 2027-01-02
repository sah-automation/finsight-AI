"""Unit tests for the source-viewer v1 application contract."""

from __future__ import annotations

import asyncio
import logging
import uuid
from decimal import Decimal
from typing import Any

import pytest

from finsight.application.source_viewer import SourceViewer
from finsight.application.source_viewer._result import build_source_viewer_result
from finsight.application.source_viewer.source_viewer_context import SourceViewerContext
from finsight.application.source_viewer.steps.audit_step import AuditStep
from finsight.application.source_viewer.steps.authorize_step import AuthorizeStep
from finsight.application.source_viewer.steps.fetch_content_step import (
    FetchContentStep,
    _FetchContentConfig,
)
from finsight.application.source_viewer.steps.fetch_original_step import FetchOriginalStep
from finsight.application.source_viewer.steps.resolve_citation_step import ResolveCitationStep
from finsight.application.source_viewer.steps.resolve_version_step import ResolveVersionStep
from finsight.core.config.models.documents_config import DocumentsConfig
from finsight.core.security.citation_locator import mint_citation_locator
from finsight.entrypoints.api.source_viewer_response import SourceViewerResponse
from tests.support.table_review import review_policy

SECRET = 'secret-key-1234567890-abcdefghijklmnopqrstuvwxyz'  # pragma: allowlist secret


class _DocRepo:
    def __init__(self, versions: dict[str, Any]) -> None:
        self.versions = versions

    async def get_document_version(self, company_id: Any, version_id: Any) -> Any:
        return self.versions.get(str(version_id))

    async def list_document_versions(self, company_id: Any, document_id: Any = None) -> list[Any]:
        return [
            v
            for v in self.versions.values()
            if document_id is None or str(v.get('document_id')) == str(document_id)
        ]

    async def get_latest_committed_version(self, company_id: Any, document_id: Any = None) -> Any:
        return next((v for v in self.versions.values() if v.get('state') == 'committed'), None)

    async def get_document(self, company_id: Any, document_id: Any) -> Any:
        return {
            'title': 'Doc',
            'document_id': document_id,
            'category': 'finance',
            'status': 'final',
        }


class _ChunkRepo:
    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self._chunks = chunks
        self._by_id = {str(c['chunk_id']): c for c in chunks}

    async def list_chunks_by_version(
        self, company_id: Any, version_id: Any, include_inactive: bool = False
    ) -> list[Any]:
        return [dict(c) for c in self._chunks if str(c.get('version_id')) == str(version_id)]

    async def get_chunk(self, company_id: Any, chunk_id: Any) -> Any:
        v = self._by_id.get(str(chunk_id))
        return dict(v) if isinstance(v, dict) else None


class _TableRepo:
    def __init__(self, tables: list[dict[str, Any]] | None = None) -> None:
        self._tables = tables or []

    async def list_document_tables(
        self,
        company_id: Any,
        version_id: Any = None,
        document_id: Any = None,
        page_number: Any = None,
    ) -> list[Any]:
        return [dict(t) for t in self._tables]

    async def get_document_table(self, company_id: Any, table_id: Any) -> Any:
        return next(
            (dict(t) for t in self._tables if str(t.get('table_id')) == str(table_id)), None
        )


class _Storage:
    async def generate_presigned_download_url(
        self, company_id: Any, key: Any, expires_in: Any = None, **kwargs: Any
    ) -> str:
        return f'https://example.invalid/{key}?expires={expires_in}'


class _Audit:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    async def record(self, **kwargs: Any) -> None:
        self.records.append(kwargs)


def _locator(company_id: str, version_id: str, chunk_id: str, **claims: Any) -> str:
    return mint_citation_locator(
        secret=SECRET,
        company_id=company_id,
        document_version_id=version_id,
        chunk_id=chunk_id,
        page_number=1,
        **claims,
    )


def _viewer(
    *,
    chunk_text: Any = 'Revenue was 10m',
    context_header: str | None = None,
    chunks: list[dict[str, Any]] | None = None,
    tables: list[dict[str, Any]] | None = None,
    max_table_rows: int | None = None,
    version: dict[str, Any] | None = None,
    audit: _Audit | None = None,
    policy: Any = None,
) -> SourceViewer:
    versions = {
        'v1': version
        or {
            'version_id': 'v1',
            'document_id': 'd1',
            'state': 'committed',
            'version': 3,
            'page_count': 2,
            'raw_object_key': 'raw/d1/v1.pdf',
        }
    }
    if chunks is None:
        chunks = [
            {
                'chunk_id': 'c1',
                'version_id': 'v1',
                'page_number': 1,
                'text': chunk_text,
                'context_header': context_header or '',
                'is_active': True,
                'needs_review': False,
            }
        ]
    return SourceViewer(
        authorize_step=AuthorizeStep(
            permission_policy=policy if policy is not None else {'viewer': {'finance': ['view']}}
        ),
        resolve_citation_step=ResolveCitationStep(signing_key=SECRET),
        resolve_version_step=ResolveVersionStep(
            document_repository=_DocRepo(versions), version_retention_days=365
        ),
        fetch_content_step=FetchContentStep(
            _FetchContentConfig(
                chunk_repository=_ChunkRepo(chunks),
                table_repository=_TableRepo(tables),
                review_policy=review_policy(),
                max_table_rows=(
                    max_table_rows
                    if max_table_rows is not None
                    else DocumentsConfig().source_viewer_max_table_rows
                ),
            )
        ),
        fetch_original_step=FetchOriginalStep(object_storage=_Storage(), ttl_seconds=300),
        audit_step=AuditStep(audit_log=audit or _Audit()),
    )


def _run(viewer: SourceViewer, **overrides: Any) -> dict[str, Any]:
    request: dict[str, Any] = {
        'company_id': 'co1',
        'role': 'viewer',
        'access_scope': ['finance'],
        'document_id': 'd1',
        'citation_locator': _locator('co1', 'v1', 'c1'),
    }
    request.update(overrides)
    return asyncio.run(viewer.run(request)).to_dict()


def test_v1_old_doc_returns_single_paragraph_block_no_legacy_fields() -> None:
    d = _run(_viewer())
    assert d['schema_version'] == 1
    assert d['status'] == 'available'
    assert d['blocks'] == [
        {'block_type': 'paragraph', 'text': 'Revenue was 10m', 'start_char': 0, 'end_char': 15}
    ]
    assert d['tables'] == []
    assert d['page_number'] == 1
    assert d['page_count'] == 2
    assert d['sheet_name'] is None
    assert d['version_number'] == 3
    assert d['document_status'] == 'final'
    assert SourceViewerResponse.model_validate(d)
    for legacy in ('table', 'content_type', 'text', 'html', 'outcome', 'result'):
        assert legacy not in d
    for sensitive in ('company_id', 'user_id', 'role', 'trace_id', 'original_link'):
        assert sensitive not in d


def test_v1_old_doc_empty_and_long_text() -> None:
    empty = _run(_viewer(chunk_text=''))
    assert SourceViewerResponse.model_validate(empty)
    assert empty['blocks'] == [
        {'block_type': 'paragraph', 'text': '', 'start_char': 0, 'end_char': 0}
    ]
    assert empty['tables'] == []

    long_text = '₹' * 500
    long_result = _run(_viewer(chunk_text=long_text))
    assert SourceViewerResponse.model_validate(long_result)
    assert long_result['blocks'][0]['end_char'] == 500


def test_v1_utf16_offsets_with_unicode_and_crlf_remap() -> None:
    raw = 'Café\r\n₹100 + €20 + e\u0301\r\nEnd'
    # Raw code point index of '₹' is 6; normalized text has '\n' at index 5.
    locator = _locator('co1', 'v1', 'c1', s=6, e=11)
    d = _run(_viewer(chunk_text=raw), citation_locator=locator)
    assert SourceViewerResponse.model_validate(d)
    normalized = d['blocks'][0]['text']
    assert '\r' not in normalized
    assert normalized.startswith('Café\n₹100')
    assert normalized[5:10] == '₹100 '
    assert d['highlight'] == {
        'highlight_type': 'text',
        'start_char': 5,
        'end_char': 10,
        'table_id': None,
        'region': None,
        'row_index': None,
        'col_index': None,
    }


def test_v1_table_with_decimal_notes_units_and_highlight() -> None:
    table = {
        'table_id': 'invoice-1',
        'headers': ['Item', 'Amount', 'Rate'],
        'rows': [
            ['Base', Decimal('1000.00'), '0.0384615384615385%'],
            ['Discount', Decimal('-12.50'), '-5%'],
        ],
        'column_types': ['text', 'currency', 'percent'],
        'notes': ['Tax excluded.'],
        'units': None,
        'currency': 'USD',
        'sheet_name': 'Invoice',
        'page': 1,
    }
    d = _run(_viewer(tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    t = d['tables'][0]
    assert t['table_id'] == 'invoice-1'
    assert t['rows'][0][1] == '1000.00'
    assert t['rows'][1][1] == '-12.50'
    assert t['column_types'] == ['text', 'currency', 'percent']
    assert t['notes'] == ['Tax excluded.']
    assert t['rows_truncated'] is False
    assert t['total_rows'] == 2
    assert t['needs_review'] is False
    assert d['blocks'][-1]['block_type'] == 'table'
    assert d['blocks'][-1]['table_id'] == 'invoice-1'


def test_v1_percent_only_null_units_and_currency_ok() -> None:
    table = {
        'table_id': 'ratios',
        'headers': ['Metric', 'FY2025'],
        'rows': [['Margin', '42.5%']],
        'column_types': ['text', 'percent'],
    }
    d = _run(_viewer(tables=[table]))
    t = d['tables'][0]
    assert t['units'] is None
    assert t['currency'] is None
    assert t['needs_review'] is False
    assert t['needs_review_reason'] is None


def test_v1_missing_units_and_currency_flags_review() -> None:
    table = {
        'table_id': 'm',
        'headers': ['Metric', 'Value'],
        'rows': [['Headcount', '120']],
    }
    d = _run(_viewer(tables=[table]))
    t = d['tables'][0]
    assert t['column_types'] == ['text', 'number']
    assert t['needs_review'] is True
    assert t['needs_review_reason'] == 'units_missing'

    table2 = {
        'table_id': 'm2',
        'headers': ['Item', 'Price'],
        'rows': [['Widget', '$10']],
        'units': 'units',
    }
    d2 = _run(_viewer(tables=[table2]))
    assert d2['tables'][0]['column_types'] == ['text', 'currency']
    assert d2['tables'][0]['needs_review'] is True
    assert d2['tables'][0]['needs_review_reason'] == 'currency_missing'


def test_v1_window_truncated_and_not_truncated_from_config() -> None:
    rows = [[f'Row {i}', str(i)] for i in range(5)]
    table = {'table_id': 'big', 'headers': ['Name', 'Value'], 'rows': rows, 'units': 'units'}
    d = _run(_viewer(tables=[table], max_table_rows=2))
    t = d['tables'][0]
    assert SourceViewerResponse.model_validate(d)
    assert t['row_offset'] == 0
    assert len(t['rows']) == 2
    assert t['total_rows'] == 5
    assert t['rows_truncated'] is True

    d2 = _run(_viewer(tables=[table], max_table_rows=10))
    t2 = d2['tables'][0]
    assert len(t2['rows']) == 5
    assert t2['rows_truncated'] is False


def test_v1_cited_row_is_inside_window_and_relative() -> None:
    rows = [[f'Row {i}', str(i)] for i in range(10)]
    table = {'table_id': 'big', 'headers': ['Name', 'Value'], 'rows': rows, 'units': 'units'}
    locator = _locator('co1', 'v1', 'c1', t='table', c='big', s=7, e=1)
    d = _run(_viewer(tables=[table], max_table_rows=3), citation_locator=locator)
    assert SourceViewerResponse.model_validate(d)
    t = d['tables'][0]
    assert d['highlight']['highlight_type'] == 'table'
    assert t['row_offset'] + d['highlight']['row_index'] == 7
    assert t['rows'][d['highlight']['row_index']][0] == 'Row 7'
    assert t['rows_truncated'] is True


def test_v1_excel_sheet_names_deduped_and_unique_table_ids() -> None:
    tables = [
        {'table_id': 'Budget', 'sheet_name': 'Budget', 'headers': ['A'], 'rows': [['1']]},
        {'table_id': 'Budget', 'sheet_name': 'Budget', 'headers': ['A'], 'rows': [['2']]},
    ]
    d = _run(_viewer(tables=tables))
    assert SourceViewerResponse.model_validate(d)
    ids = [t['table_id'] for t in d['tables']]
    assert len(ids) == len(set(ids)) == 2
    refs = [b['table_id'] for b in d['blocks'] if b['block_type'] == 'table']
    assert refs == ids


def test_v1_no_sensitive_fields_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_marker = 'SENSITIVE-CITATION-CONTENT-XYZ'  # pragma: allowlist secret
    with caplog.at_level(logging.DEBUG):
        _run(_viewer(chunk_text=secret_marker))
    assert secret_marker not in caplog.text


def test_v1_missing_max_table_rows_fails_loudly() -> None:
    """Config-driven row limit never falls back to a silent hard-coded default."""
    ctx = SourceViewerContext(text='Revenue was 10m')
    with pytest.raises(ValueError, match='max_table_rows'):
        build_source_viewer_result(ctx, 'success', {'document_id': 'd1'})


def test_v1_utf16_offsets_with_astral_character() -> None:
    """Code-point locator offsets map to UTF-16 offsets for non-BMP characters."""
    raw = 'A😀\r\nB'
    # Code-point index of 'B' is 5; in normalized UTF-16 text 'B' starts at 4.
    locator = _locator('co1', 'v1', 'c1', s=5, e=6)
    d = _run(_viewer(chunk_text=raw), citation_locator=locator)
    assert SourceViewerResponse.model_validate(d)
    normalized = d['blocks'][0]['text']
    assert normalized == 'A😀\nB'
    assert d['highlight'] == {
        'highlight_type': 'text',
        'start_char': 4,
        'end_char': 5,
        'table_id': None,
        'region': None,
        'row_index': None,
        'col_index': None,
    }


def test_v1_uuid_typed_version_entity_ids_serialize_as_strings() -> None:
    """Real Postgres entities carry ``uuid.UUID`` ids; the v1 contract requires strings.

    Regression for the prod outage where every citation 404'd: the version
    entity's ``document_id`` (a ``uuid.UUID``) flowed into the result and
    ``SourceViewerResponse`` rejected the non-str value.
    """
    doc_uuid = uuid.UUID('3477041d-c426-4d9d-9906-2090dc4b088f')
    ver_uuid = uuid.UUID('06ec7c0d-0e4e-455b-81e7-09bb327a90ae')
    version = {
        'id': ver_uuid,
        'version_id': ver_uuid,
        'document_id': doc_uuid,
        'company_id': 'co1',
        'state': 'committed',
        'version': 1,
        'page_count': 3,
        'raw_object_key': 'raw/d/v1.pdf',
    }
    chunks = [
        {
            'chunk_id': 'c1',
            'version_id': 'v1',
            'page_number': 1,
            'text': 'Revenue was 10m',
            'is_active': True,
            'needs_review': False,
        }
    ]
    d = _run(_viewer(chunks=chunks, version=version))
    parsed = SourceViewerResponse.model_validate(d)
    assert parsed.document_id == str(doc_uuid)
    assert isinstance(parsed.document_id, str)
    assert isinstance(d['document_version'], str)


def test_v1_ragged_single_cell_note_row_is_padded_to_header_width() -> None:
    """A single-cell note row among wide rows must not crash or break the contract.

    Regression for the prod Budget XLSX shape (6-column headers with a 1-cell
    "Note:" row): column-type inference indexed past the short row. The note is
    lifted into `notes` so data rows stay rectangular and the frontend can render
    it as a full-width (colspan) note row.
    """
    table = {
        'table_id': 'budget-1',
        'headers': ['Line item', 'Q1 Budget', 'Q1 Actual', 'Q2 Budget', 'Q2 Actual', 'Variance'],
        'rows': [
            ['Salaries', '100', '110', '120', '130', '-10'],
            ['Note: figures are unaudited'],
        ],
        'units': 'USD',
    }
    d = _run(_viewer(tables=[table]))
    parsed = SourceViewerResponse.model_validate(d)
    t = d['tables'][0]
    assert all(len(row) == 6 for row in t['rows'])
    assert len(t['rows']) == 1  # note row moved out of data rows
    assert t['rows'][0][0] == 'Salaries'
    assert t['notes'] == ['Note: figures are unaudited']
    assert len(t['column_types']) == 6
    assert parsed.tables[0].notes == ['Note: figures are unaudited']


def test_v1_table_shaped_chunk_does_not_duplicate_table_rows_in_paragraph() -> None:
    """When the chunk text is the table content, do not render it twice."""
    table = {
        'table_id': 't1',
        'headers': ['Line item', 'Quarter', 'Budget', 'Actual'],
        'rows': [
            ['Revenue', 'Q1 2026', '1250000', '1200000'],
            ['Revenue', 'Q2 2026', '1300000', '1350000'],
        ],
        'units': 'USD',
        'currency': 'USD',
    }
    chunk_text = (
        'Sheet: Budget vs Actual\n'
        'Test Company - Budget vs Actual FY2026 (USD)\n'
        'Line item\tQuarter\tBudget\tActual\n'
        'Revenue\tQ1 2026\t1250000\t1200000\n'
        'Revenue\tQ2 2026\t1300000\t1350000'
    )
    d = _run(_viewer(chunk_text=chunk_text, tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    paras = [b for b in d['blocks'] if b['block_type'] == 'paragraph']
    assert len(paras) == 1
    assert 'Sheet: Budget vs Actual' in paras[0]['text']
    assert 'Revenue\tQ1 2026' not in paras[0]['text']
    assert 'Line item\tQuarter' not in paras[0]['text']
    table_blocks = [b for b in d['blocks'] if b['block_type'] == 'table']
    assert len(table_blocks) == 1
    assert d['tables'][0]['rows'][0][0] == 'Revenue'


def test_v1_repeated_header_row_is_not_rendered_twice() -> None:
    """DOCX/HTML table payloads sometimes repeat the header as the first data row."""
    table = {
        'table_id': 't1',
        'headers': ['Product', 'Unit price (USD)', 'Minimum order'],
        'rows': [
            ['Product', 'Unit price (USD)', 'Minimum order'],
            ['Steel rods 10mm', '120.00', '100'],
        ],
        'units': 'USD',
    }
    d = _run(_viewer(tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    assert d['tables'][0]['rows'] == [['Steel rods 10mm', '120.00', '100']]
    assert d['tables'][0]['total_rows'] == 1


def test_v1_pdf_space_separated_table_rows_are_not_duplicated() -> None:
    """PDF text often renders table columns separated by spaces instead of tabs."""
    table = {
        'table_id': 't1',
        'headers': ['Line item', 'Q1 2026', 'FY 2026'],
        'rows': [['Revenue', '1,200,000', '5,330,000']],
        'units': 'USD',
    }
    chunk_text = (
        'Test Company\nIncome Statement, Fiscal Year 2026\n'
        'Line item Q1 2026 FY 2026\n'
        'Revenue 1,200,000 5,330,000'
    )
    d = _run(_viewer(chunk_text=chunk_text, tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    paras = [b for b in d['blocks'] if b['block_type'] == 'paragraph']
    assert len(paras) == 1
    assert paras[0]['text'] == 'Test Company\nIncome Statement, Fiscal Year 2026'
    assert len([b for b in d['blocks'] if b['block_type'] == 'table']) == 1


def test_v1_scanned_cell_per_line_table_is_not_duplicated() -> None:
    """Scanned PDFs emit one cell per line; drop the exact cell sequence."""
    table = {
        'table_id': 't1',
        'headers': ['Description', 'Qty', 'Amount'],
        'rows': [
            ['Steel sheets 2mm', '100', '45,000.00'],
            ['Delivery charge', '1', '1,500.00'],
        ],
        'units': 'USD',
    }
    chunk_text = (
        'INVOICE\n'
        'Invoice No: INV-2026-0912\n'
        'Description\nQty\nAmount\n'
        'Steel sheets 2mm\n100\n45,000.00\n'
        'Delivery charge\n1\n1,500.00\n'
        'Payment terms: Net 30.'
    )
    d = _run(_viewer(chunk_text=chunk_text, tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    paras = [b for b in d['blocks'] if b['block_type'] == 'paragraph']
    assert len(paras) == 1
    assert paras[0]['text'] == 'INVOICE\nInvoice No: INV-2026-0912\nPayment terms: Net 30.'
    assert len([b for b in d['blocks'] if b['block_type'] == 'table']) == 1


def test_v1_table_title_uses_metadata_heading_for_generic_id() -> None:
    """DOCX metadata title becomes table.title; only spreadsheets get sheet_name."""
    table = {
        'table_id': 'table-1',
        'headers': ['Product', 'Unit price (USD)', 'Minimum order'],
        'rows': [['Steel rods 10mm', '120.00', '100']],
        'metadata': {'title': '2. Pricing', 'heading': '2. Pricing'},
    }
    d = _run(_viewer(tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    assert d['tables'][0]['title'] == '2. Pricing'
    assert d['tables'][0]['sheet_name'] is None


def test_v1_spreadsheet_table_keeps_sheet_name_and_title() -> None:
    table = {
        'table_id': 'budget',
        'sheet_name': 'Budget FY26',
        'headers': ['Line', 'Amount'],
        'rows': [['Revenue', '1000']],
        'metadata': {'title': 'Budget FY26'},
    }
    d = _run(_viewer(tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    assert d['tables'][0]['sheet_name'] == 'Budget FY26'
    assert d['tables'][0]['title'] == 'Budget FY26'


def test_v1_header_currency_iso_code_suppresses_false_review_flag() -> None:
    """'Unit price (USD)' plus a quantity column is not a review trigger."""
    table = {
        'table_id': 'supply-1',
        'headers': ['Product', 'Unit price (USD)', 'Minimum order'],
        'rows': [['Steel rods 10mm', '120.00', '100']],
        'metadata': {'title': '2. Pricing'},
    }
    d = _run(_viewer(tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    t = d['tables'][0]
    assert t['needs_review'] is False
    assert t['needs_review_reason'] is None
    assert t['currency'] == 'USD'
    assert d['needs_review'] is False
    assert d['needs_review_reason'] is None


def test_v1_top_level_review_reason_matches_flagged_table() -> None:
    table = {
        'table_id': 'supply-1',
        'headers': ['Product', 'Unit price', 'Quantity'],
        'rows': [['Widget', '120.00', '10']],
    }
    d = _run(_viewer(tables=[table]))
    assert SourceViewerResponse.model_validate(d)
    assert d['needs_review'] is True
    assert d['needs_review_reason'] == 'currency_missing'
    assert d['tables'][0]['needs_review_reason'] == 'currency_missing'


def test_v1_missing_review_policy_fails_loudly() -> None:
    """The shared review rule never falls back to a hidden default."""
    ctx = SourceViewerContext(
        text='',
        tables=[{'headers': ['A'], 'rows': [['1']]}],
        max_table_rows=200,
    )
    with pytest.raises(ValueError, match='review_policy'):
        build_source_viewer_result(ctx, 'success', {'document_id': 'd1'})


def test_v1_table_citation_without_cited_row_has_no_highlight() -> None:
    """Never fabricate row 0 when the locator has no cited row in the window."""
    table = {
        'table_id': 't1',
        'headers': ['Name', 'Value'],
        'rows': [['First', '1'], ['Second', '2']],
        'units': 'units',
    }
    locator = _locator('co1', 'v1', 'c1', t='table', c='t1')
    d = _run(_viewer(chunk_text='', tables=[table], max_table_rows=1), citation_locator=locator)
    assert SourceViewerResponse.model_validate(d)
    assert d['highlight'] is None
