"""Contract tests for the mounted source-viewer GET handlers (issue #392).

Verifies the source-viewer HTTP surface is mounted under
``/documents`` with authenticated identity enforcement and that unavailable /
unauthorized citations collapse to a single non-leaking ``not_available``
screen instead of leaking another company's content or an error detail.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.application.source_viewer.models import SourceViewerResult
from finsight.core.config import reset_config
from finsight.entrypoints.api import source_viewer

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
DOCUMENT_ID = '10000000-0000-4000-8000-000000000001'
CITATION_ID = 'cit:v1:10000000-0000-4000-8000-000000000001:p1'

HEADERS = {'x-company-id': COMPANY, 'x-role': 'corporate_finance_planners'}
SOURCE_PATH = f'/documents/{DOCUMENT_ID}/citations/{CITATION_ID}/source'
ORIGINAL_PATH = f'{SOURCE_PATH}/original'


@dataclass
class _FakeUseCase:
    """Stand-in for the wired ``SourceViewer`` use case."""

    result: SourceViewerResult

    async def run(self, **kwargs: Any) -> SourceViewerResult:
        return self.result


def _build_app(result: SourceViewerResult) -> FastAPI:
    reset_config()
    app = FastAPI()
    app.include_router(source_viewer.router)
    source_viewer.get_source_viewer_use_case = lambda: _FakeUseCase(result)  # type: ignore[assignment]
    return app


@pytest.fixture
def app_available() -> FastAPI:
    return _build_app(
        SourceViewerResult(
            status='available',
            document_id=DOCUMENT_ID,
            text='The revenue figure is $1.2M.',
            document_title='Quarterly Report',
            document_version='v1',
            version_id='10000000-0000-4000-8000-000000000002',
            page_number=1,
            original_available=True,
            original_link='https://example.com/original.pdf',
        )
    )


@pytest.fixture
def app_unavailable() -> FastAPI:
    return _build_app(SourceViewerResult(status='not_available'))


def test_source_content_route_returns_cited_version(app_available: FastAPI) -> None:
    """A citation click returns the cited version's content, never a swap."""
    with TestClient(app_available) as client:
        response = client.get(SOURCE_PATH, headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'available'
    assert body['document_id'] == DOCUMENT_ID
    assert body['text'] == 'The revenue figure is $1.2M.'
    assert body['document_title'] == 'Quarterly Report'


def test_source_original_route_returns_link_when_granted(app_available: FastAPI) -> None:
    """``Open full document`` is only available when the API grants it."""
    with TestClient(app_available) as client:
        response = client.get(ORIGINAL_PATH, headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'available'
    assert body['original_available'] is True
    assert body['original_link'] == 'https://example.com/original.pdf'


def test_unavailable_citation_is_not_available_not_leaked(app_unavailable: FastAPI) -> None:
    """Purged or no-access citations share one non-leaking not_available screen."""
    with TestClient(app_unavailable) as client:
        response = client.get(SOURCE_PATH, headers=HEADERS)

    assert response.status_code == 404
    assert response.json() == {'status': 'not_available'}


def test_missing_identity_is_denied(app_available: FastAPI) -> None:
    """Unauthenticated citation clicks are denied rather than served content."""
    with TestClient(app_available) as client:
        response = client.get(SOURCE_PATH)

    assert response.status_code == 403


def test_original_unavailable_is_not_available(app_unavailable: FastAPI) -> None:
    """The original link endpoint also collapses to not_available when denied."""
    with TestClient(app_unavailable) as client:
        response = client.get(ORIGINAL_PATH, headers=HEADERS)

    assert response.status_code == 404
    assert response.json() == {'status': 'not_available'}
