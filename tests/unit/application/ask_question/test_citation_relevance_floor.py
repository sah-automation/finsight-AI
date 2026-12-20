"""Citations must clear the same relevance floor as the evidence gate (#577)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from finsight.adapters.tracing.disabled_tracer import DisabledTracer
from finsight.application.ask_question import AskQuestion
from finsight.core.config.loader import load_config
from finsight.core.types import CompanyId, RequestContext, Role, TraceId, UserId

pytestmark = pytest.mark.unit

_ANSWER = 'Margins fell because costs rose.'


class _LLM:
    async def complete(
        self,
        company_id: Any,
        messages: Any = None,
        prompt: Any = None,
        question: Any = None,
        **kwargs: Any,
    ) -> Any:
        class _Result:
            content = _ANSWER
            model = 'primary-model'

        return _Result()


class _Search:
    def __init__(self, candidates: list[dict[str, Any]]) -> None:
        self.candidates = candidates

    async def search(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        return self.candidates


class _Reranker:
    def __init__(self, candidates: list[dict[str, Any]] | None = None) -> None:
        self.candidates = candidates

    async def rerank(self, *args: Any, **kwargs: Any) -> Any:
        return self.candidates


class _FailingReranker:
    async def rerank(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError('reranker unavailable')


class _Embedding:
    async def embed(self, *args: Any, **kwargs: Any) -> Any:
        return [0.1, 0.2]


class _Metrics:
    async def list_metrics(self, *args: Any, **kwargs: Any) -> Any:
        return []


class _Cache:
    async def get(self, *args: Any, **kwargs: Any) -> Any:
        return None

    async def set(self, *args: Any, **kwargs: Any) -> Any:
        return None


class _Waiting:
    async def run(self, *args: Any, **kwargs: Any) -> Any:
        work = kwargs.get('work')
        if work is None and len(args) >= 2:
            work = args[1]
        if callable(work):
            result = work()
            if asyncio.iscoroutine(result):
                return await result
            return result
        return None


def _orchestrator(
    candidates: list[dict[str, Any]],
    reranker: Any,
    *,
    tracing: Any = None,
) -> AskQuestion:
    return AskQuestion(
        config=load_config('test'),
        llm_gateway=_LLM(),
        embedding_provider=_Embedding(),
        hybrid_search=_Search(candidates),
        reranker=reranker,
        metric_repository=_Metrics(),
        answer_cache=_Cache(),
        waiting_line=_Waiting(),
        tracing=tracing,
        signing_key='secret-key-1234567890',
    )


def _context() -> RequestContext:
    return RequestContext(
        company_id=CompanyId('co1'),
        user_id=UserId('u1'),
        role=Role.EXECUTIVE_LEADERSHIP,
        trace_id=TraceId('t1'),
        permissions={},
        access_scope=[],
    )


def test_reranker_up_shows_only_citations_at_or_above_evidence_floor() -> None:
    candidates = [
        {
            'document_id': 'relevant',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'page_number': 4,
            'rerank_score': 0.30,
        },
        {
            'document_id': 'noise',
            'document_version': 'v1',
            'chunk_id': 'c2',
            'page_number': 9,
            'rerank_score': 0.29,
        },
    ]

    result = asyncio.run(
        _orchestrator(candidates, _Reranker(candidates)).run(_context(), 'Why did margins fall?')
    )

    assert getattr(result, 'answer', None) == _ANSWER
    citations = getattr(result, 'citations', [])
    assert [getattr(c, 'chunk_id', None) for c in citations] == ['c1']


def test_citation_floor_span_records_dropped_candidate_count() -> None:
    tracer = DisabledTracer()
    candidates = [
        {
            'document_id': 'relevant',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'page_number': 4,
            'rerank_score': 0.30,
        },
        {
            'document_id': 'noise',
            'document_version': 'v1',
            'chunk_id': 'c2',
            'page_number': 9,
            'rerank_score': 0.29,
        },
    ]

    asyncio.run(
        _orchestrator(candidates, _Reranker(candidates), tracing=tracer).run(
            _context(), 'Why did margins fall?'
        )
    )

    spans = [
        span
        for span in tracer.emitted_spans(CompanyId('co1'))
        if span.name == 'citation_relevance_floor'
    ]
    assert spans
    assert spans[-1].attributes['candidates_dropped_below_floor'] == 1


def test_reranker_down_shows_only_citations_at_or_above_search_score_floor() -> None:
    candidates = [
        {
            'document_id': 'relevant',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'page_number': 4,
            'search_score': 0.50,
        },
        {
            'document_id': 'noise',
            'document_version': 'v1',
            'chunk_id': 'c2',
            'page_number': 9,
            'search_score': 0.49,
        },
    ]

    result = asyncio.run(
        _orchestrator(candidates, _FailingReranker()).run(_context(), 'Why did margins fall?')
    )

    assert getattr(result, 'answer', None) == _ANSWER
    citations = getattr(result, 'citations', [])
    assert [getattr(c, 'chunk_id', None) for c in citations] == ['c1']
