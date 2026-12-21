"""Citations must clear the same relevance floor as the evidence gate (#577)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from finsight.adapters.tracing.disabled_tracer import DisabledTracer
from finsight.application.ask_question import AskQuestion
from finsight.core.config.loader import load_config
from finsight.core.types import CompanyId, RequestContext, Role, TraceId, UserId

pytestmark = pytest.mark.unit

_ANSWER = 'Margins fell because costs rose.'


class _LLM:
    def __init__(self, answer: str = _ANSWER) -> None:
        self.answer = answer

    async def complete(
        self,
        company_id: Any,
        messages: Any = None,
        prompt: Any = None,
        question: Any = None,
        **kwargs: Any,
    ) -> Any:
        class _Result:
            content = ''
            model = 'primary-model'

        result = _Result()
        result.content = self.answer
        return result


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


class _SufficientEvidence:
    """Stand-in used only to reach citation building for all-below-floor data."""

    def check(self, *args: Any, **kwargs: Any) -> Any:
        class _Result:
            sufficient = True
            reason = None

        return _Result()


class _KpiPort:
    async def list(self, *args: Any, **kwargs: Any) -> Any:
        return [
            {
                'kpi_code': 'revenue',
                'period': '2024-Q1',
                'chart_period': '2024-Q1',
                'value': '1000000',
                'computation_status': 'computed',
                'document_version_id': 'v1',
            }
        ]


class _ChartPort:
    async def get(self, *args: Any, **kwargs: Any) -> Any:
        return {
            'datasets': [
                {
                    'label': 'Revenue',
                    'data': ['100'],
                    'points': [{'value': '100', 'computation_status': 'computed'}],
                }
            ],
            'variance_rows': [],
            'export': {},
        }


class _TablePort:
    async def get(self, *args: Any, **kwargs: Any) -> Any:
        return None

    async def list_tables_for_citation(self, *args: Any, **kwargs: Any) -> Any:
        return []


def _structured_config() -> Any:
    config = load_config('test')
    question_flow = config.question_flow.model_copy(update={'structured_blocks_enabled': True})
    return config.model_copy(update={'question_flow': question_flow})


def _orchestrator(
    candidates: list[dict[str, Any]],
    reranker: Any,
    *,
    tracing: Any = None,
    config: Any = None,
    llm: Any = None,
    kpi_port: Any = None,
    chart_port: Any = None,
    table_port: Any = None,
) -> AskQuestion:
    return AskQuestion(
        config=config or load_config('test'),
        llm_gateway=llm or _LLM(),
        embedding_provider=_Embedding(),
        hybrid_search=_Search(candidates),
        reranker=reranker,
        metric_repository=_Metrics(),
        answer_cache=_Cache(),
        waiting_line=_Waiting(),
        tracing=tracing,
        signing_key='secret-key-1234567890',
        kpi_port=kpi_port,
        chart_port=chart_port,
        table_port=table_port,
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


def test_candidates_without_scores_pass_through_the_floor() -> None:
    candidates = [
        {
            'document_id': 'scored',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'rerank_score': 0.90,
        },
        {
            'document_id': 'legacy',
            'document_version': 'v1',
            'chunk_id': 'c2',
        },
    ]

    result = asyncio.run(
        _orchestrator(candidates, _Reranker(candidates)).run(_context(), 'Why did margins fall?')
    )

    citations = getattr(result, 'citations', [])
    assert [getattr(c, 'chunk_id', None) for c in citations] == ['c1', 'c2']


def test_cap_and_dedup_run_after_the_floor() -> None:
    candidates = [
        {'document_id': 'd1', 'document_version': 'v1', 'chunk_id': 'c1', 'rerank_score': 0.9},
        {'document_id': 'd2', 'document_version': 'v1', 'chunk_id': 'weak', 'rerank_score': 0.1},
        {'document_id': 'd3', 'document_version': 'v1', 'chunk_id': 'c2', 'rerank_score': 0.9},
        {'document_id': 'd4', 'document_version': 'v1', 'chunk_id': 'c3', 'rerank_score': 0.9},
        {'document_id': 'd5', 'document_version': 'v1', 'chunk_id': 'c4', 'rerank_score': 0.9},
        {'document_id': 'd6', 'document_version': 'v1', 'chunk_id': 'c5', 'rerank_score': 0.9},
        {'document_id': 'd1', 'document_version': 'v1', 'chunk_id': 'c1', 'rerank_score': 0.9},
    ]

    result = asyncio.run(
        _orchestrator(candidates, _Reranker(candidates)).run(_context(), 'Why did margins fall?')
    )

    citations = getattr(result, 'citations', [])
    assert [getattr(c, 'chunk_id', None) for c in citations] == ['c1', 'c2', 'c3', 'c4', 'c5']


def test_config_without_retrieval_thresholds_is_legacy_safe() -> None:
    config = SimpleNamespace(
        switches=SimpleNamespace(
            answer_cache_enabled=True,
            parallel_steps=True,
            detailed_tracing_enabled=True,
            usage_metering_enabled=True,
        )
    )
    candidates = [
        {
            'document_id': 'scored',
            'document_version': 'v1',
            'chunk_id': 'c0',
            'rerank_score': 0.9,
        },
        {
            'document_id': 'legacy',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'rerank_score': 0.1,
        },
    ]

    result = asyncio.run(
        _orchestrator(candidates, _Reranker(candidates), config=config).run(
            _context(), 'Why did margins fall?'
        )
    )

    citations = getattr(result, 'citations', [])
    assert [getattr(c, 'chunk_id', None) for c in citations] == ['c0', 'c1']


def test_all_below_floor_falls_through_to_no_citations() -> None:
    candidates = [
        {'document_id': 'weak1', 'document_version': 'v1', 'chunk_id': 'c1', 'rerank_score': 0.1},
        {'document_id': 'weak2', 'document_version': 'v1', 'chunk_id': 'c2', 'rerank_score': 0.2},
    ]
    orchestrator = _orchestrator(candidates, _Reranker(candidates))
    orchestrator._evidence_checker = _SufficientEvidence()

    result = asyncio.run(orchestrator.run(_context(), 'Why did margins fall?'))

    assert getattr(result, 'insufficient_data', False) is True
    assert getattr(result, 'reason', None) == 'no_citations'
    assert getattr(result, 'citations', []) == []


def test_reranker_up_dropped_numbers_are_not_whitelisted() -> None:
    candidates = [
        {
            'document_id': 'keep',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'text': 'Kept value 42.',
            'rerank_score': 0.9,
        },
        {
            'document_id': 'drop',
            'document_version': 'v1',
            'chunk_id': 'c2',
            'text': 'Noise value 99.',
            'rerank_score': 0.1,
        },
    ]

    result = asyncio.run(
        _orchestrator(candidates, _Reranker(candidates), llm=_LLM('Value is 99.')).run(
            _context(), 'What was the value?'
        )
    )

    assert getattr(result, 'insufficient_data', False) is True
    assert getattr(result, 'reason', None) == 'number_mismatch'


def test_reranker_down_dropped_numbers_are_not_whitelisted() -> None:
    candidates = [
        {
            'document_id': 'keep',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'text': 'Kept value 42.',
            'search_score': 0.9,
        },
        {
            'document_id': 'drop',
            'document_version': 'v1',
            'chunk_id': 'c2',
            'text': 'Noise value 99.',
            'search_score': 0.1,
        },
    ]

    result = asyncio.run(
        _orchestrator(candidates, _FailingReranker(), llm=_LLM('Value is 99.')).run(
            _context(), 'What was the value?'
        )
    )

    assert getattr(result, 'insufficient_data', False) is True
    assert getattr(result, 'reason', None) == 'number_mismatch'


def test_structured_blocks_use_the_filtered_citation_list() -> None:
    candidates = [
        {
            'document_id': 'relevant1',
            'document_version': 'v1',
            'chunk_id': 'c1',
            'text': 'Revenue 1000000.',
            'rerank_score': 0.9,
        },
        {
            'document_id': 'noise',
            'document_version': 'v1',
            'chunk_id': 'weak',
            'rerank_score': 0.1,
        },
        {
            'document_id': 'relevant2',
            'document_version': 'v1',
            'chunk_id': 'c2',
            'rerank_score': 0.8,
        },
    ]

    result = asyncio.run(
        _orchestrator(
            candidates,
            _Reranker(candidates),
            config=_structured_config(),
            kpi_port=_KpiPort(),
            chart_port=_ChartPort(),
            table_port=_TablePort(),
        ).run(_context(), 'What was the revenue trend?')
    )

    answer_citations = getattr(result, 'citations', [])
    assert [getattr(c, 'chunk_id', None) for c in answer_citations] == ['c1', 'c2']

    blocks = getattr(result, 'blocks', [])
    kpi_block = next(block for block in blocks if getattr(block, 'block_type', None) == 'table')
    chart_block = next(block for block in blocks if getattr(block, 'block_type', None) == 'chart')
    assert [getattr(c, 'chunk_id', None) for c in kpi_block.citations] == ['c1']
    assert [getattr(c, 'chunk_id', None) for c in chart_block.citations] == ['c1', 'c2']
