"""Bedrock Rerank adapter tests (boto3 path, no litellm needed)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import boto3

from finsight.adapters.rerank.cohere_reranker import CohereReranker
from finsight.core.types import CompanyId

COMPANY = CompanyId('company-a')


def _config(region: str = 'us-east-1') -> SimpleNamespace:
    reranker = SimpleNamespace(
        provider='bedrock',
        model='cohere.rerank-v3-5:0',
        top_n=20,
        timeout_seconds=1,
        max_retries=0,
        batch_size=10,
    )
    retrieval = SimpleNamespace(
        evidence_min_score=0.30,
        evidence_min_search_score=0.50,
        evidence_min_chunks=1,
    )
    switches = SimpleNamespace(reranker_enabled=True)
    models = SimpleNamespace(region=region)
    return SimpleNamespace(
        reranker=reranker,
        retrieval=retrieval,
        switches=switches,
        models=models,
    )


def _candidates() -> list[dict[str, Any]]:
    return [
        {'chunk_id': 'c1', 'company_id': str(COMPANY), 'text': 'Revenue was 100.'},
        {'chunk_id': 'c2', 'company_id': str(COMPANY), 'text': 'Profit was 20.'},
        {'chunk_id': 'c3', 'company_id': str(COMPANY), 'text': 'Debt was 40.'},
    ]


class _FakeBedrockClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def rerank(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        # Bedrock returns camelCase ``relevanceScore`` and ``index``.
        return {
            'results': [
                {'index': 0, 'relevanceScore': 0.2},
                {'index': 1, 'relevanceScore': 0.9},
                {'index': 2, 'relevanceScore': 0.5},
            ]
        }


def test_bedrock_rerank_calls_agent_runtime_and_parses_scores() -> None:
    client = _FakeBedrockClient()
    reranker = CohereReranker(config=_config(), bedrock_client=client)

    result = asyncio.run(
        reranker.rerank(COMPANY, question='Which was profit?', candidates=_candidates())
    )

    assert [candidate['chunk_id'] for candidate in result] == ['c2', 'c3', 'c1']
    assert result.fallback is False

    assert len(client.calls) == 1
    call = client.calls[0]
    assert call['queries'][0]['textQuery']['text'] == 'Which was profit?'
    assert [
        source['inlineDocumentSource']['textDocument']['text'] for source in call['sources']
    ] == [
        'Revenue was 100.',
        'Profit was 20.',
        'Debt was 40.',
    ]
    configuration = call['rerankingConfiguration']['bedrockRerankingConfiguration']
    assert configuration['numberOfResults'] == 3
    assert (
        configuration['modelConfiguration']['modelArn']
        == 'arn:aws:bedrock:us-east-1::foundation-model/cohere.rerank-v3-5:0'
    )


def test_bedrock_rerank_scores_follow_explicit_indices() -> None:
    """An explicit ``index: 0`` must not fall through to the response position.

    Bedrock returns results sorted by relevance, so the candidate at batch
    position 0 can appear anywhere in the response; ``index or position``
    misattributed its score and let a later result overwrite it (prod rerank
    path, Dec 2026).
    """

    class _ReorderClient:
        def rerank(self, **kwargs: Any) -> dict[str, Any]:
            return {
                'results': [
                    {'index': 2, 'relevanceScore': 0.9},
                    {'index': 0, 'relevanceScore': 0.5},
                    {'index': 1, 'relevanceScore': 0.1},
                ]
            }

    reranker = CohereReranker(config=_config(), bedrock_client=_ReorderClient())

    result = asyncio.run(
        reranker.rerank(COMPANY, question='Which was profit?', candidates=_candidates())
    )

    # Attribution: c3=0.9, c1=0.5, c2=0.1 → order c3, c1, c2.
    assert [candidate['chunk_id'] for candidate in result] == ['c3', 'c1', 'c2']


def test_bedrock_rerank_uses_configured_region(monkeypatch: Any) -> None:
    captured: dict[str, Any] = {}
    client = _FakeBedrockClient()

    def fake_client(service: str, *, region_name: str) -> _FakeBedrockClient:
        captured['service'] = service
        captured['region'] = region_name
        return client

    monkeypatch.setattr(boto3, 'client', fake_client)
    reranker = CohereReranker(config=_config(region='eu-west-1'))

    asyncio.run(reranker.rerank(COMPANY, question='Which was profit?', candidates=_candidates()))

    assert captured == {'service': 'bedrock-agent-runtime', 'region': 'eu-west-1'}
    assert (
        client.calls[0]['rerankingConfiguration']['bedrockRerankingConfiguration'][
            'modelConfiguration'
        ]['modelArn']
        == 'arn:aws:bedrock:eu-west-1::foundation-model/cohere.rerank-v3-5:0'
    )


def test_bedrock_rerank_failure_falls_back_to_search_order() -> None:
    class _BrokenClient:
        def rerank(self, **kwargs: Any) -> dict[str, Any]:
            raise RuntimeError('bedrock unavailable')

    reranker = CohereReranker(config=_config(), bedrock_client=_BrokenClient())

    result = asyncio.run(
        reranker.rerank(COMPANY, question='Which was profit?', candidates=_candidates())
    )

    assert [candidate['chunk_id'] for candidate in result] == ['c1', 'c2', 'c3']
    assert result.fallback is True
    assert result.fallback_mode == 'search_order'
