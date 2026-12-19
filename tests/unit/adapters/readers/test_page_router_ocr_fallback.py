"""PageRouter OCR fallback tests for the configured Tesseract pilot reader.

Tesseract binaries are not present in the ingestion Lambda image. When the
configured scan reader cannot run, the router must use the registered Textract
reader while ``ocr_fallback_enabled`` is on, and must fail loudly when it is
off (issue #570).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from finsight.adapters.readers.page_router import PageRouter
from finsight.core.types import CompanyId
from finsight.domain.value_objects.reader_result import ReaderResult

pytestmark = pytest.mark.unit

COMPANY = CompanyId('company-a')


class _FakeReader:
    def __init__(self, result: ReaderResult | None = None, error: Exception | None = None) -> None:
        self.result = result or ReaderResult()
        self.error = error
        self.calls = 0

    async def read(self, company_id: Any, content: Any = None, **kwargs: Any) -> ReaderResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.result


def _router(*, fallback_enabled: bool) -> tuple[PageRouter, _FakeReader]:
    primary = _FakeReader(ReaderResult(text=''))
    scan = _FakeReader(error=FileNotFoundError('pdftoppm: No such file or directory'))
    textract = _FakeReader(ReaderResult(text='OCR text from invoice', page_numbers=[1]))
    registry = {'textract': textract}
    config = SimpleNamespace(switches=SimpleNamespace(ocr_fallback_enabled=fallback_enabled))
    router = PageRouter(
        reader=primary,
        scan_reader=scan,
        readers=registry,
        reader_registry=registry,
        config=config,
        page_router_enabled=True,
    )
    return router, textract


def _image_only_page() -> dict[str, Any]:
    return {
        'text': '',
        'images': [object()],
        'tables': [],
        'table_count': 0,
        'lines': [],
        'rects': [],
    }


async def test_ocr_page_uses_textract_when_scan_reader_binary_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, textract = _router(fallback_enabled=True)
    monkeypatch.setattr(router, '_inspect_pages', lambda *_args: [_image_only_page()])

    result = await router.read(COMPANY, b'%PDF-1.4 fake', filename='Invoice_Scanned.pdf')

    assert result.text == 'OCR text from invoice'
    assert textract.calls == 1


async def test_ocr_fallback_switch_off_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router, textract = _router(fallback_enabled=False)
    monkeypatch.setattr(router, '_inspect_pages', lambda *_args: [_image_only_page()])

    with pytest.raises(FileNotFoundError):
        await router.read(COMPANY, b'%PDF-1.4 fake', filename='Invoice_Scanned.pdf')

    assert textract.calls == 0
