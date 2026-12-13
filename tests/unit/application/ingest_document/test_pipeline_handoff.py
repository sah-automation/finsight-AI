"""Step Functions step-handoff contract (issue #513).

Every ingestion step runs in its own Lambda invocation, so the object a step
returns becomes the next step's ``state``. That object must:

* be JSON-serialisable (it is stored in the execution state),
* carry the run identifiers (company/document/version/key) so step 2..n can
  resolve the same document, and
* never carry document content or live port objects (embeddings, chunks,
  reader output, repository entities).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from finsight.application.ingest_document.pipeline_step_worker import PipelineStepWorker
from finsight.domain.value_objects.reader_result import ReaderResult

pytestmark = pytest.mark.unit

DOC_TEXT = 'super secret balance sheet 12345'
KEY = 'acme/documents/d1/versions/v1/report.pdf'
REQUEST = {
    'company_id': 'acme',
    'document_id': 'd1',
    'version_id': 'v1',
    'key': KEY,
}


class _FakeReader:
    def __init__(self, text: str = DOC_TEXT) -> None:
        self._result = ReaderResult(
            text=text,
            tables=[{'rows': [['Revenue', '100']]}],
            page_numbers=[1],
            confidence=None,
        )

    async def read(self, company_id: Any, source: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def read_document(self, company_id: Any, source: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def extract(self, company_id: Any, source: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def parse(self, company_id: Any, source: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def extract_text(self, company_id: Any, source: Any, **kwargs: Any) -> ReaderResult:
        return self._result


class _FakeEmbedding:
    dimensions = 4
    model_id = 'fake-embed'

    async def embed(self, company_id: Any, texts: Any, **kwargs: Any) -> list[list[float]]:
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]


def _worker(step_name: str) -> PipelineStepWorker:
    return PipelineStepWorker(
        step_name=step_name,
        reader=_FakeReader(),
        embedding=_FakeEmbedding(),
        config=None,
        delta_tracking=True,
    )


@pytest.mark.asyncio
async def test_chained_state_payload_runs_second_step_with_original_identifiers() -> None:
    """A real first-step result used as ``state`` must resolve step 2's run."""

    first = await _worker('read').handle(dict(REQUEST))

    second = await _worker('chunk').handle({'step': 'Chunk', 'state': first})

    assert second['company_id'] == 'acme'
    assert second['version_id'] == 'v1'
    assert second['document_id'] == 'd1'
    assert second['key'] == KEY
    assert second['chunk_count'] >= 1


@pytest.mark.asyncio
async def test_nested_context_payload_runs_step_with_original_identifiers() -> None:
    """The shape reported in #513: identifiers only inside ``state.context``."""

    payload = {
        'step': 'Chunk',
        'state': {
            'step': 'read',
            'status': 'processing',
            'version': None,
            'context': {
                'company_id': 'acme',
                'version_id': 'v1',
                'document_id': 'd1',
                'key': KEY,
            },
        },
    }

    result = await _worker('chunk').handle(payload)

    assert result['company_id'] == 'acme'
    assert result['version_id'] == 'v1'
    assert result['document_id'] == 'd1'
    assert result['chunk_count'] >= 1


@pytest.mark.asyncio
async def test_top_level_identifiers_win_over_nested_context() -> None:
    payload = {
        'company_id': 'top-level',
        'version_id': 'v-top',
        'document_id': 'd-top',
        'key': 'top-level/documents/d-top/versions/v-top/report.pdf',
        'context': {'company_id': 'nested', 'version_id': 'v-nested'},
    }

    result = await _worker('chunk').handle(payload)

    assert result['company_id'] == 'top-level'
    assert result['version_id'] == 'v-top'
    assert result['document_id'] == 'd-top'


@pytest.mark.asyncio
@pytest.mark.parametrize('step_name', ['read', 'delta', 'chunk', 'embed', 'cache', 'cascade'])
async def test_every_step_result_is_json_serialisable_and_content_free(step_name: str) -> None:
    result = await _worker(step_name).handle(dict(REQUEST))

    serialised = json.dumps(result)
    assert DOC_TEXT not in serialised
    assert '12345' not in serialised
    for content_key in (
        'reader_result',
        'text',
        'extracted_text',
        'chunks',
        'vectors',
        'metrics',
        'chunk_entities',
        'changed_chunk_entities',
        'embed_chunks',
        'page_hashes',
        'chunk_diff',
        'page_diff',
    ):
        assert content_key not in result, f'{step_name} leaked {content_key}'
    # A live entity must never be handed to Step Functions.
    assert 'version' not in result
    assert result['version_id'] == 'v1'


@pytest.mark.asyncio
async def test_read_result_reports_content_length_instead_of_content() -> None:
    result = await _worker('read').handle(dict(REQUEST))

    assert result['text_length'] == len(DOC_TEXT)
    assert result['metric_count'] >= 1


@pytest.mark.asyncio
async def test_handoff_context_is_a_plain_identifier_mapping() -> None:
    result = await _worker('read').handle(dict(REQUEST))

    context = result['context']
    assert isinstance(context, dict)
    assert context['company_id'] == 'acme'
    assert context['version_id'] == 'v1'
    assert context['document_id'] == 'd1'
    assert context['key'] == KEY
    json.dumps(context)
