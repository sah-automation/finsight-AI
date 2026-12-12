"""Span completion tests for ingestion pipeline steps (#499).

Each pipeline step (read, chunk, delta, embed, save, cascade) must emit exactly
one completion span with ``duration_ms`` and ``outcome`` so ingestion latency is
visible in observability (ADR-0007).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from finsight.adapters.tracing.disabled_tracer import DisabledTracer
from finsight.adapters.tracing.tracing_adapter import TracingAdapter
from finsight.application.ingest_document import IngestionPipeline, pipeline_step_worker
from finsight.core.errors import DocumentVersionNotFoundError
from finsight.domain.value_objects.reader_result import ReaderResult

pytestmark = pytest.mark.unit

COMPANY = 'co1'
STEP_NAMES = ['read', 'delta', 'chunk', 'embed', 'save', 'cascade']


class _FakeReader:
    def __init__(self, text: str = 'doc text') -> None:
        self._result = ReaderResult(text=text, tables=[], page_numbers=[], confidence=None)

    async def read(self, company_id: Any, key: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def read_document(self, company_id: Any, key: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def extract(self, company_id: Any, key: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def parse(self, company_id: Any, key: Any, **kwargs: Any) -> ReaderResult:
        return self._result

    async def extract_text(self, company_id: Any, key: Any, **kwargs: Any) -> ReaderResult:
        return self._result


class _MissingVersionRepository:
    async def get_document_version(self, *args: Any, **kwargs: Any) -> Any:
        raise DocumentVersionNotFoundError('version missing')


def _context(company_id: str = COMPANY) -> SimpleNamespace:
    return SimpleNamespace(
        company_id=company_id,
        version_id='v1',
        document_id='doc1',
        key='',
    )


def _pipeline(tracing: Any = None, text: str = 'doc text', **kwargs: Any) -> IngestionPipeline:
    return IngestionPipeline(
        reader=_FakeReader(text=text),
        config=None,
        delta_tracking=True,
        tracing=tracing,
        **kwargs,
    )


def test_run_pipeline_emits_completion_span_per_step() -> None:
    tracer = DisabledTracer()
    result = asyncio.run(_pipeline(tracer).run_pipeline(_context()))

    assert result.get('status') == 'completed'
    spans = tracer.emitted_spans(COMPANY)
    assert [span.name for span in spans] == STEP_NAMES
    for span in spans:
        attributes = span.attributes
        assert isinstance(attributes.get('duration_ms'), (int, float)), (
            f'missing duration_ms on {span.name}'
        )
        assert attributes['duration_ms'] >= 0
        assert attributes.get('outcome') == 'success'
        assert attributes.get('step') == span.name
        # Company identity is hashed, never the raw id (ADR-0007).
        assert attributes.get('company_hash')
        assert COMPANY not in str(attributes)


def test_step_spans_carry_payload_free_signals() -> None:
    tracer = DisabledTracer()
    embedder = SimpleNamespace(model_id='fake-embed-model')
    asyncio.run(_pipeline(tracer, embedding=embedder).run_pipeline(_context()))

    by_name = {span.name: span.attributes for span in tracer.emitted_spans(COMPANY)}
    assert by_name['read']['branch'] == 'delta'
    assert isinstance(by_name['read']['metric_count'], int)
    assert by_name['delta']['branch'] == 'delta'
    assert by_name['chunk']['chunk_count'] >= 1
    assert by_name['embed']['embedded_count'] >= 0
    assert by_name['embed']['model_name'] == 'fake-embed-model'
    assert by_name['save']['chunk_count'] >= 0
    assert by_name['cascade']['affected_count'] >= 0


def test_step_spans_never_carry_document_content() -> None:
    tracer = DisabledTracer()
    asyncio.run(_pipeline(tracer, text='super secret balance sheet').run_pipeline(_context()))

    spans = tracer.emitted_spans(COMPANY)
    assert spans
    for span in spans:
        assert 'super secret balance sheet' not in str(span.attributes)
        assert 'text' not in span.attributes
        assert 'chunks' not in span.attributes


def test_step_spans_carry_the_adr_standard_attribute_set() -> None:
    tracer = TracingAdapter(service_name='test', enabled=True)
    asyncio.run(_pipeline(tracer).run_pipeline(_context()))

    span = next(s for s in tracer.emitted_spans(COMPANY) if s.name == 'chunk')

    assert {
        'step',
        'company_hash',
        'duration',
        'duration_ms',
        'outcome',
        'cache_hit',
        'retry_count',
        'queue_wait',
        'chunk_count',
    } <= set(span.attributes)


class _RecordingTracer:
    """Fake tracing port that records the operations it is asked to trace."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def start_span(
        self,
        company_id: object,
        operation: str | None = None,
        *,
        attributes: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        self.calls.append((str(company_id), str(operation)))


def test_run_pipeline_wraps_each_step_in_run_traced_step() -> None:
    tracer = _RecordingTracer()

    result = asyncio.run(_pipeline(tracer).run_pipeline(_context()))

    assert result.get('status') == 'completed'
    assert tracer.calls == [(COMPANY, name) for name in STEP_NAMES]


def test_zero_extraction_emits_only_read_span() -> None:
    tracer = DisabledTracer()
    result = asyncio.run(_pipeline(tracer, text='').run_pipeline(_context()))

    assert result.get('status') == 'failed'
    spans = tracer.emitted_spans(COMPANY)
    assert [span.name for span in spans] == ['read']
    assert spans[0].attributes.get('outcome') == 'success'
    assert isinstance(spans[0].attributes.get('duration_ms'), (int, float))


def test_failed_step_emits_failure_span() -> None:
    tracer = DisabledTracer()
    pipeline = _pipeline(tracer, document_repository=_MissingVersionRepository())

    with pytest.raises(DocumentVersionNotFoundError):
        asyncio.run(pipeline.run_pipeline(_context()))

    spans = tracer.emitted_spans(COMPANY)
    assert [span.name for span in spans] == ['read']
    assert spans[0].attributes.get('outcome') == 'failure'
    assert isinstance(spans[0].attributes.get('duration_ms'), (int, float))


def test_direct_step_invocation_emits_named_span() -> None:
    """Step Functions invokes one worker per step; each must still emit a span."""
    tracer = DisabledTracer()
    worker = pipeline_step_worker.PipelineStepWorker(
        step_name='chunk',
        reader=_FakeReader(),
        config=None,
        delta_tracking=True,
        tracing=tracer,
    )

    asyncio.run(worker.run({'company_id': COMPANY, 'version_id': 'v1', 'key': ''}))

    spans = tracer.emitted_spans(COMPANY)
    assert [span.name for span in spans] == ['chunk']
    assert spans[0].attributes.get('step') == 'chunk'
    assert spans[0].attributes.get('outcome') == 'success'


def test_run_named_step_emits_span_for_the_named_step() -> None:
    tracer = DisabledTracer()
    worker = pipeline_step_worker.PipelineStepWorker(
        reader=_FakeReader(),
        config=None,
        delta_tracking=True,
        tracing=tracer,
    )

    asyncio.run(worker.run_named_step('read', {'company_id': COMPANY, 'version_id': 'v1'}))

    spans = tracer.emitted_spans(COMPANY)
    assert [span.name for span in spans] == ['read']
    assert spans[0].attributes.get('outcome') == 'success'


def test_pipeline_without_tracer_still_runs() -> None:
    result = asyncio.run(_pipeline(tracing=None).run_pipeline(_context()))

    assert result.get('status') == 'completed'
