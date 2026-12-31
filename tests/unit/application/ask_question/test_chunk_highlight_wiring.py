"""Answer-time chunk highlight span wiring for AskQuestion (Group 2)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from finsight.application.ask_question import AskQuestion
from finsight.core.security.citation_locator import decode_citation_locator
from finsight.core.types import CompanyId, RequestContext, Role, TraceId, UserId
from tests.unit.application.ask_question.test_ask_question_orchestration import (
    _LLM,
    _Cache,
    _Embedding,
    _Metrics,
    _Reranker,
    _Search,
    _Tracing,
    _Waiting,
)
from tests.unit.core.config.test_config_validation import _base_config, _make

if TYPE_CHECKING:
    from finsight.core.config import Config

ANSWER = 'Steel rods are priced per ton.'
BODY = '2. Pricing\nSteel rods are priced per ton.\nPayment net 30.'


class _ChunkSearch(_Search):
    async def search(self, company_id: Any = None, *args: Any, **kwargs: Any) -> Any:
        return [
            {
                'document_id': 'doc1',
                'document_version': 'v1',
                'chunk_id': 'chunk-1',
                'page_number': 1,
                'score': 0.9,
                'text': BODY,
                'context_header': '2. Pricing\n',
            }
        ]


def _context() -> RequestContext:
    return RequestContext(
        company_id=CompanyId('co1'),
        user_id=UserId('u1'),
        role=Role.EXECUTIVE_LEADERSHIP,
        trace_id=TraceId('t1'),
        permissions={},
        access_scope=[],
    )


def _config(*, highlight: str) -> Config:
    data = _base_config()
    data['switches']['ordered_blocks'] = 'ordered_blocks_v1'
    data['documents']['ordered_blocks_reprocess_complete'] = True
    data['switches']['chunk_highlight'] = highlight
    return _make(data)


def _orchestrator(config: Config) -> AskQuestion:
    return AskQuestion(
        config=config,
        llm_gateway=_LLM(answer=ANSWER),
        embedding_provider=_Embedding(),
        hybrid_search=_ChunkSearch(),
        reranker=_Reranker(),
        metric_repository=_Metrics(),
        answer_cache=_Cache(),
        waiting_line=_Waiting(),
        tracing=_Tracing(),
        signing_key='secret-key-1234567890',
    )


class TestChunkHighlightWiring:
    def test_switch_on_mints_body_relative_span_locator(self) -> None:
        result = asyncio.run(
            _orchestrator(_config(highlight='on')).run(_context(), 'What is the price?')
        )
        citations = getattr(result, 'citations', [])
        assert citations
        payload = decode_citation_locator(citations[0].citation_locator)
        assert payload['t'] == 'chunk_span'
        assert payload['c'] == 'chunk-1'
        # Offsets are relative to chunk body (without header)
        body = BODY[len('2. Pricing\n') :]  # strip header
        assert body[payload['s'] : payload['e']] == ANSWER
        assert payload['s'] == body.index(ANSWER)

    def test_switch_off_keeps_legacy_locator(self) -> None:
        result = asyncio.run(
            _orchestrator(_config(highlight='off')).run(_context(), 'What is the price?')
        )
        citations = getattr(result, 'citations', [])
        assert citations
        payload = decode_citation_locator(citations[0].citation_locator)
        assert payload['t'] != 'chunk_span'
