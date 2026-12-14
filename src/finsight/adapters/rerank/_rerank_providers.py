"""Reranker provider dispatch: local, Bedrock, and litellm backends.

Kept separate from ``_rerank_operations`` so the operation helpers stay under
the project's file-size limit. Bedrock uses ``bedrock-agent-runtime`` via
boto3 instead of litellm because the production API package omits litellm
(llm_transport=remote_gateway).
"""

from __future__ import annotations

import asyncio
from typing import Any

from ._rerank_helpers import _config_value, _local_score, _metering_model_id, _text


def _is_local_provider(self: Any) -> bool:
    """True when the configured reranker runs locally and never calls the network."""
    provider = _text(getattr(self, 'provider', '') or '').lower()
    model = _text(getattr(self, 'model', '') or '')
    return provider in {'local', 'self_hosted', 'none', ''} or model.startswith('self_hosted/')


async def _call_litellm_or_local(
    self: Any, question: str, documents: list[str], batch: list[Any]
) -> object:
    """Use litellm.rerank for real providers; bedrock uses boto3 (keeps API zip slim)."""
    model = _metering_model_id(self)
    provider = _text(getattr(self, 'provider', '') or '').lower()
    # Local/self-hosted/empty provider: deterministic local score, no network.
    if _is_local_provider(self):
        return [_local_score(question, candidate) for candidate in batch]

    if provider == 'bedrock' or model.startswith('bedrock/'):
        return await _call_bedrock_rerank(self, question, documents)

    try:
        import litellm  # noqa: PLC0415 - lazily imported only for non-Bedrock providers
    except Exception as exc:  # pragma: no cover - defensive
        raise RuntimeError('litellm is required for non-bedrock rerank providers') from exc
    kwargs: dict[str, Any] = {
        'model': model,
        'query': question,
        'documents': documents,
        'top_n': len(documents),
    }
    if provider and not model.startswith(f'{provider}/'):
        kwargs['custom_llm_provider'] = provider
    return await litellm.arerank(**kwargs)


def _config_region(config: Any) -> str:
    """Resolve the AWS region from ``models.region``, falling back to ``us-east-1``."""
    if config is not None:
        models = (
            config.get('models') if isinstance(config, dict) else getattr(config, 'models', None)
        )
        region = (
            models.get('region') if isinstance(models, dict) else getattr(models, 'region', None)
        )
        if region:
            return _text(region)
        direct = _config_value(config, 'region', default=None)
        if direct:
            return _text(direct)
    return 'us-east-1'


async def _call_bedrock_rerank(self: Any, question: str, documents: list[str]) -> object:
    """Call Amazon Bedrock Rerank via bedrock-agent-runtime (no litellm needed)."""
    region = _config_region(getattr(self, 'config', None))
    # The runtime keeps the provider prefix out of ``model``; Bedrock wants the
    # foundation-model ARN, which is region-scoped.
    model = _text(getattr(self, 'model', '') or '')
    model_arn = (
        model if model.startswith('arn:') else f'arn:aws:bedrock:{region}::foundation-model/{model}'
    )

    def _call() -> dict[str, Any]:
        client = getattr(self, 'bedrock_client', None)
        if client is None:
            import boto3  # type: ignore[import-untyped]  # noqa: PLC0415

            client = boto3.client('bedrock-agent-runtime', region_name=region)
        response = client.rerank(
            queries=[{'type': 'TEXT', 'textQuery': {'text': question}}],
            sources=[
                {
                    'type': 'INLINE',
                    'inlineDocumentSource': {'type': 'TEXT', 'textDocument': {'text': doc}},
                }
                for doc in documents
            ],
            rerankingConfiguration={
                'type': 'BEDROCK_RERANKING_MODEL',
                'bedrockRerankingConfiguration': {
                    'numberOfResults': len(documents),
                    'modelConfiguration': {'modelArn': model_arn},
                },
            },
        )
        return dict(response)

    return await asyncio.to_thread(_call)
