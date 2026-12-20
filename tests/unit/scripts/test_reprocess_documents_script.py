"""Tests for scripts.reprocess_documents helper behavior."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any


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


def test_run_targets_maps_prod_to_production_config(monkeypatch: Any) -> None:
    mod = _load_module()
    loaded: list[str] = []

    def fake_load_config(environment: str) -> object:
        loaded.append(environment)
        return object()

    async def fake_backfill_one(container: object, target: dict[str, str]) -> int:
        return 1

    def fake_build_container(*, config: object) -> object:
        return config

    monkeypatch.setattr(mod, 'load_config', fake_load_config)
    monkeypatch.setattr(mod, 'build_container', fake_build_container)
    monkeypatch.setattr(mod, 'backfill_one', fake_backfill_one)

    result = asyncio.run(
        mod.run_targets(
            environment='prod',
            targets=[mod.parse_target('c1:d1:v1:report.pdf')],
        )
    )

    assert result == 0
    assert loaded == ['production']
