"""Integration tests for the mounted source-viewer GET handlers (issue #392).

Exercises the mounted FastAPI routes end to end through a real
:class:`finsight.application.source_viewer.SourceViewer` pipeline wired to fake
repository steps. Verifies company-scope enforcement, the cited version is
returned (never swapped), and purged / no-access citations share one
non-leaking ``not_available`` screen.

Tests build fakes and wire them through the composition root
(``finsight.composition.providers``) rather than monkey-patching imports, per
CODING_STANDARDS §8.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.application.source_viewer import SourceViewer
from finsight.application.source_viewer.step_result import StepResult
from finsight.application.source_viewer.steps.authorize_step import AuthorizeStep
from finsight.composition import providers
from finsight.composition.composition_container import CompositionContainer
from finsight.core.config import reset_config
from finsight.core.config.models.documents_config import DocumentsConfig
from finsight.entrypoints.api import source_viewer
from tests.support.table_review import review_policy

if TYPE_CHECKING:
    from finsight.application.source_viewer.source_viewer_context import SourceViewerContext

pytestmark = pytest.mark.integration

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
OTHER_COMPANY = '7e1a0000-0000-4000-8000-000000000002'
DOCUMENT_ID = '10000000-0000-4000-8000-000000000001'
CITATION_ID = 'citation-123'  # no dots, so the citation step continues

HEADERS = {'x-company-id': COMPANY, 'x-role': 'corporate_finance_planners'}
OTHER_HEADERS = {'x-company-id': OTHER_COMPANY, 'x-role': 'corporate_finance_planners'}
ADMIN_HEADERS = {'x-company-id': COMPANY, 'x-role': 'company_admin'}

SOURCE_PATH = f'/documents/{DOCUMENT_ID}/citations/{CITATION_ID}/source'
ORIGINAL_PATH = f'{SOURCE_PATH}/original'

# Role matrix used by the real AuthorizeStep: planners may read/view_original
# invoices; company_admin is denied financial content by the step itself.
_PERMISSIONS_MATRIX = {
    'corporate_finance_planners': {
        'categories': {'invoice': ['read', 'view_original']},
        'role_actions': [],
    },
}


class _ContinueStep:
    """A step that always continues the pipeline."""

    async def run(self, context: Any) -> StepResult:
        return StepResult.continue_(context)


class _ResolveVersionStep:
    """Resolves the cited version and enforces company scope."""

    def __init__(self, company_id: str) -> None:
        self._company_id = company_id

    async def run(self, context: SourceViewerContext) -> StepResult:
        if str(context.company_id or '') != self._company_id:
            return StepResult.stop_with_not_available(context)
        context.version_obj = SimpleNamespace(
            company_id=self._company_id,
            document_id=DOCUMENT_ID,
            category='invoice',
            state='committed',
        )
        context.document_id = DOCUMENT_ID
        context.document_title = 'Quarterly Report'
        context.category = 'invoice'
        context.newer_available = False
        return StepResult.continue_(context)


class _FetchContentStep:
    """Returns the cited version's text content."""

    async def run(self, context: SourceViewerContext) -> StepResult:
        context.text = 'The revenue figure is $1.2M.'
        context.content_type = 'text'
        context.needs_review = False
        context.max_table_rows = DocumentsConfig().source_viewer_max_table_rows
        context.review_policy = review_policy()
        return StepResult.continue_(context)


class _FetchOriginalStep:
    """Grants a link to open the full original document."""

    async def run(self, context: SourceViewerContext) -> StepResult:
        context.original_available = True
        context.signed_original_link = 'https://example.com/original.pdf'
        context.original_link_expires_at = '2026-12-22T20:00:00Z'
        return StepResult.continue_(context)


class _StopStep:
    """A step that always stops the pipeline as not available."""

    async def run(self, context: SourceViewerContext) -> StepResult:
        return StepResult.stop_with_not_available(context)


def _build_viewer() -> SourceViewer:
    return SourceViewer(
        authorize_step=AuthorizeStep(permission_policy=_PERMISSIONS_MATRIX),
        resolve_citation_step=_ContinueStep(),
        resolve_version_step=_ResolveVersionStep(COMPANY),
        fetch_content_step=_FetchContentStep(),
        fetch_original_step=_FetchOriginalStep(),
        audit_step=_ContinueStep(),
    )


def _build_app(viewer: SourceViewer | None = None) -> FastAPI:
    reset_config()
    app = FastAPI()
    app.include_router(source_viewer.router)

    fake_viewer = viewer or _build_viewer()
    # Wire the fake use case through the composition root (proper DI per
    # CODING_STANDARDS §8) instead of monkey-patching an import.
    container = CompositionContainer(
        config=None,
        ask_use_case=fake_viewer,
        upload_use_case=fake_viewer,
        documents=fake_viewer,
        onboarding_use_case=fake_viewer,
        source_viewer_use_case=fake_viewer,
    )
    previous = providers._container  # type: ignore[attr-defined]
    providers.init(container)
    return app, previous


@pytest.fixture
def app() -> Any:
    app_obj, previous = _build_app()
    yield app_obj
    providers._container = previous  # type: ignore[attr-defined]
    reset_config()


def test_citation_click_returns_cited_version_content(app: FastAPI) -> None:
    """A citation click returns the cited document's content, never a swap."""
    with TestClient(app) as client:
        response = client.get(SOURCE_PATH, headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'available'
    assert body['document_id'] == DOCUMENT_ID
    assert body['document_title'] == 'Quarterly Report'
    assert body['blocks'] == [
        {
            'block_type': 'paragraph',
            'text': 'The revenue figure is $1.2M.',
            'start_char': 0,
            'end_char': 28,
        }
    ]
    assert body['tables'] == []
    assert body['schema_version'] == 1


def test_cited_version_is_not_swapped(app: FastAPI) -> None:
    """The resolved version is the cited version (document id echoes the cite)."""
    with TestClient(app) as client:
        response = client.get(SOURCE_PATH, headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body['document_id'] == DOCUMENT_ID


def test_company_scope_enforcement_other_company(app: FastAPI) -> None:
    """A different company cannot read another company's document version."""
    with TestClient(app) as client:
        response = client.get(SOURCE_PATH, headers=OTHER_HEADERS)

    assert response.status_code == 404
    assert response.json() == {'status': 'not_available'}


def test_company_admin_denied(app: FastAPI) -> None:
    """System admin is denied financial content (no leakage)."""
    with TestClient(app) as client:
        response = client.get(SOURCE_PATH, headers=ADMIN_HEADERS)

    assert response.status_code == 404
    assert response.json() == {'status': 'not_available'}


def test_unavailable_citation_shares_one_screen() -> None:
    """Purged / no-access citations collapse to one non-leaking not_available screen."""

    class _StopViewer:
        async def run(self, context: SourceViewerContext) -> StepResult:
            return StepResult.stop_with_not_available(context)

    app_obj, previous = _build_app(_StopViewer())
    try:
        with TestClient(app_obj) as client:
            response = client.get(SOURCE_PATH, headers=HEADERS)
    finally:
        providers._container = previous  # type: ignore[attr-defined]
        reset_config()

    assert response.status_code == 404
    assert response.json() == {'status': 'not_available'}


def test_original_link_only_when_granted(app: FastAPI) -> None:
    """``Open full document`` is only available when the API grants it."""
    with TestClient(app) as client:
        response = client.get(ORIGINAL_PATH, headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'available'
    assert body['original_available'] is True
    assert body['original_link'] == 'https://example.com/original.pdf'


def test_missing_identity_is_denied(app: FastAPI) -> None:
    """Unauthenticated citation clicks are denied rather than served content."""
    with TestClient(app) as client:
        response = client.get(SOURCE_PATH)

    assert response.status_code == 404
    # Dependency returns FastAPI default format; pipeline returns {'status': 'not_available'}
    body = response.json()
    assert body.get('status') == 'not_available' or body.get('detail') == 'Not available'


@pytest.mark.parametrize(
    ('exception', 'status_code', 'expected'),
    [
        (RuntimeError('postgres connection lost'), 503, {'status': 'unavailable'}),
        (OSError('s3 storage unavailable'), 503, {'status': 'unavailable'}),
        (OSError('disk full'), 503, {'status': 'unavailable'}),
        (ConnectionError('reset by peer'), 503, {'status': 'unavailable'}),
        (RuntimeError('throttling limit reached'), 429, {'status': 'busy'}),
        (ValueError('tampered locator'), 404, {'status': 'not_available'}),
    ],
    ids=[
        'db_failure',
        'storage_failure',
        'storage_type_only',
        'connection_type_only',
        'busy',
        'tampered_locator',
    ],
)
def test_error_mapping_without_existence_leak(
    exception: Exception, status_code: int, expected: dict[str, str]
) -> None:
    """Infrastructure failures map to 503/429; invalid/tampered input stays 404."""

    class _FailingStep:
        async def run(self, context: SourceViewerContext) -> StepResult:
            raise exception

    viewer = SourceViewer(
        authorize_step=AuthorizeStep(permission_policy=_PERMISSIONS_MATRIX),
        resolve_citation_step=_ContinueStep(),
        resolve_version_step=_ResolveVersionStep(COMPANY),
        fetch_content_step=_FailingStep(),
        fetch_original_step=_FetchOriginalStep(),
        audit_step=_ContinueStep(),
    )
    app_obj, previous = _build_app(viewer)
    try:
        with TestClient(app_obj) as client:
            response = client.get(SOURCE_PATH, headers=HEADERS)
    finally:
        providers._container = previous  # type: ignore[attr-defined]
        reset_config()

    assert response.status_code == status_code
    assert response.json() == expected
