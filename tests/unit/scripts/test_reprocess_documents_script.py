"""Tests for scripts.reprocess_documents helper behavior."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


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

    async def fake_backfill_one(
        container: object, target: dict[str, str], *, reader: object = None
    ) -> int:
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


def _fake_read(*args: object, **kwargs: object) -> None:
    return None


def test_select_reader_prefers_container_page_router() -> None:
    mod = _load_module()
    ingestion_reader = SimpleNamespace(read=_fake_read)
    registry_reader = SimpleNamespace(read=_fake_read)

    selected = mod._select_reader(
        SimpleNamespace(
            page_router=None,
            ingestion=SimpleNamespace(page_router=None, reader=ingestion_reader),
            reader_registry=SimpleNamespace(page_router=registry_reader),
        )
    )

    assert selected is ingestion_reader


def test_read_tables_fetches_source_and_calls_reader_with_company_id_and_bytes() -> None:
    mod = _load_module()
    calls: list[tuple[Any, ...]] = []
    reader_result = SimpleNamespace(tables=[{'table_id': 'table-1', 'rows': []}])

    class FakeReader:
        async def read(self, company_id: Any, content: Any, **kwargs: Any) -> Any:
            calls.append(('reader', company_id, content, kwargs))
            return reader_result

    class FakeStorage:
        async def get_object(self, company_id: Any, key: Any, **kwargs: Any) -> bytes:
            calls.append(('storage', company_id, key, kwargs))
            return b'%PDF-fixture'

    container = SimpleNamespace(
        object_storage=FakeStorage(),
        ingestion=SimpleNamespace(page_router=FakeReader(), reader=None),
        reader_registry=SimpleNamespace(page_router=None),
    )

    result = asyncio.run(
        mod._read_tables(
            container,
            key='c1/documents/d1/versions/v1/report.pdf',
            company_id='c1',
            filename='report.pdf',
        )
    )

    assert result is reader_result
    assert calls[0] == (
        'storage',
        'c1',
        'c1/documents/d1/versions/v1/report.pdf',
        {},
    )
    assert calls[1][0] == 'reader'
    assert calls[1][1] == 'c1'
    assert calls[1][2] == b'%PDF-fixture'
    assert calls[1][3]['filename'] == 'report.pdf'
    assert calls[1][3]['key'].endswith('report.pdf')


def test_resolve_reader_selects_registered_reader_by_name() -> None:
    mod = _load_module()
    textract = SimpleNamespace(read=_fake_read)
    container = SimpleNamespace(reader_registry=SimpleNamespace(textract=textract))

    assert mod._resolve_reader(container, 'textract') is textract
    with pytest.raises(ValueError, match='Unknown reader'):
        mod._resolve_reader(container, 'missing')


def test_read_tables_uses_forced_reader_instead_of_configured_reader() -> None:
    mod = _load_module()
    calls: list[tuple[Any, ...]] = []
    forced_result = SimpleNamespace(tables=[{'table_id': 'table-1', 'rows': []}])

    class ForcedReader:
        async def read(self, company_id: Any, content: Any, **kwargs: Any) -> Any:
            calls.append(('forced', company_id, content, kwargs))
            return forced_result

    class ConfiguredReader:
        async def read(self, company_id: Any, content: Any, **kwargs: Any) -> Any:
            calls.append(('configured', company_id, content, kwargs))
            return SimpleNamespace(tables=[])

    class FakeStorage:
        async def get_object(self, company_id: Any, key: Any, **kwargs: Any) -> bytes:
            return b'%PDF-fixture'

    container = SimpleNamespace(
        object_storage=FakeStorage(),
        ingestion=SimpleNamespace(page_router=ConfiguredReader(), reader=None),
        reader_registry=SimpleNamespace(page_router=None),
    )

    result = asyncio.run(
        mod._read_tables(
            container,
            key='c1/documents/d1/versions/v1/scan.pdf',
            company_id='c1',
            filename='scan.pdf',
            forced_reader=ForcedReader(),
        )
    )

    assert result is forced_result
    assert len(calls) == 1
    assert calls[0][0] == 'forced'
    assert calls[0][2] == b'%PDF-fixture'
