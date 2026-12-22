"""Contract tests for the shared source-viewer v1 fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from finsight.entrypoints.api.source_viewer_response import SourceViewerResponse

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures' / 'source_viewer'
VALID = sorted(FIXTURES.glob('*.json'))
INVALID = sorted(FIXTURES.glob('invalid_*.json'))
LEGACY_KEYS = {
    'table',
    'content_type',
    'text',
    'html',
    'company_id',
    'user_id',
    'role',
    'trace_id',
    'outcome',
    'result',
    'ok',
    'available',
    'title',
    'version',
    'version_id',
    'page',
    'locator',
    'citation',
    'original_link',
    'highlight_row',
}


@pytest.mark.contract
@pytest.mark.parametrize(
    'path', [p for p in VALID if not p.name.startswith('invalid_')], ids=lambda p: p.stem
)
def test_valid_fixtures_satisfy_v1_contract(path: Path) -> None:
    payload = json.loads(path.read_text(encoding='utf-8'))
    parsed = SourceViewerResponse.model_validate(payload)
    assert parsed.model_dump(by_alias=True) == payload
    assert not LEGACY_KEYS.intersection(payload)


@pytest.mark.contract
@pytest.mark.parametrize('path', INVALID, ids=lambda p: p.stem)
def test_invalid_fixtures_are_rejected(path: Path) -> None:
    payload = json.loads(path.read_text(encoding='utf-8'))
    with pytest.raises(ValidationError):
        SourceViewerResponse.model_validate(payload)


@pytest.mark.contract
def test_response_schema_forbids_additional_properties() -> None:
    schema = SourceViewerResponse.model_json_schema()
    assert schema['additionalProperties'] is False
    definitions = schema.get('$defs', {})
    for name, definition in definitions.items():
        if definition.get('type') == 'object':
            assert definition.get('additionalProperties') is False, name
