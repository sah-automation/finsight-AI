"""Tests for scripts.reprocess_documents helper behavior."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_module() -> object:
    script = Path(__file__).resolve().parents[3] / 'scripts' / 'reprocess_documents.py'
    spec = importlib.util.spec_from_file_location('reprocess_documents_script', script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_context_uses_storage_key_layout() -> None:
    mod = _load_module()
    ctx = mod.build_reprocess_context(
        company_id='c1',
        document_id='d1',
        version_id='v1',
        filename='report.pdf',
    )
    assert ctx.company_id == 'c1'
    assert ctx.document_id == 'd1'
    assert ctx.version_id == 'v1'
    assert ctx.key == 'c1/documents/d1/versions/v1/report.pdf'


def test_parse_target_accepts_company_document_version_filename() -> None:
    mod = _load_module()
    target = mod.parse_target('c1:d1:v1:report.pdf')
    assert target == {
        'company_id': 'c1',
        'document_id': 'd1',
        'version_id': 'v1',
        'filename': 'report.pdf',
    }
