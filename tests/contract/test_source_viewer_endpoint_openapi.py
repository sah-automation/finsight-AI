"""Runtime validation of source-viewer endpoint responses against OpenAPI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.composition import providers
from finsight.composition.composition_container import CompositionContainer
from finsight.core.config import reset_config
from finsight.entrypoints.api import source_viewer

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures' / 'source_viewer'
VALID_FIXTURES = sorted(p for p in FIXTURES.glob('*.json') if not p.name.startswith('invalid_'))
OPENAPI = json.loads(
    (Path(__file__).resolve().parents[2] / 'docs' / 'openapi.json').read_text(encoding='utf-8')
)
PATH = '/documents/10000000-0000-4000-8000-000000000001/citations/citation-123/source'
HEADERS = {
    'x-company-id': '7e1a0000-0000-4000-8000-000000000001',
    'x-role': 'corporate_finance_planners',
}


class _FixtureViewer:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    async def run(self, context: Any = None, **kwargs: Any) -> dict[str, Any]:
        return dict(self._payload)


def _client(viewer: _FixtureViewer) -> tuple[TestClient, Any]:
    reset_config()
    app = FastAPI()
    app.include_router(source_viewer.router)
    container = CompositionContainer(
        config=None,
        ask_use_case=viewer,
        upload_use_case=viewer,
        documents=viewer,
        onboarding_use_case=viewer,
        source_viewer_use_case=viewer,
    )
    previous = providers._container  # type: ignore[attr-defined]
    providers.init(container)
    return TestClient(app), previous


@pytest.mark.contract
@pytest.mark.parametrize('path', VALID_FIXTURES, ids=lambda p: p.stem)
def test_endpoint_response_matches_published_openapi_schema(path: Path) -> None:
    """The endpoint emits the exact declared v1 schema, with no extra keys."""
    payload = json.loads(path.read_text(encoding='utf-8'))
    client, previous = _client(_FixtureViewer(payload))
    try:
        response = client.get(PATH, headers=HEADERS)
    finally:
        providers._container = previous  # type: ignore[attr-defined]
        reset_config()

    assert response.status_code == 200
    body = response.json()
    schema = OPENAPI['components']['schemas']['SourceViewerResponse']
    jsonschema.validate(
        instance=body,
        schema={'components': {'schemas': OPENAPI['components']['schemas']}, **schema},
    )
    assert set(body) == set(schema['properties'])
