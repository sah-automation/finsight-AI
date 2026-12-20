"""Tests for the self-hosted placeholder alias (prod gateway outage, Dec 2026).

The config-switch guide mandates ``self_hosted/open_model_small`` as fallback 3,
but no self-hosted server exists: litellm rejects the string with
``LLM Provider NOT provided``. The adapter resolves the placeholder to a
routable in-region model at provider-call build time.
"""

from __future__ import annotations

from finsight.adapters.llm._llm_gateway_stream import _build_provider_call
from finsight.adapters.llm._self_hosted_alias import (
    SELF_HOSTED_ALIASES,
    resolve_model_alias,
)

TARGET = 'bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0'


def test_placeholder_maps_to_routable_bedrock_model() -> None:
    assert resolve_model_alias('self_hosted/open_model_small') == TARGET


def test_routable_models_pass_through_unchanged() -> None:
    for model_id in (
        'bedrock/us.anthropic.claude-sonnet-5-5',
        'gemini/gemini-3.6-flash',
        # The reranker placeholder is out of scope for the answer-chain alias.
        'self_hosted/cross_encoder_small',
    ):
        assert resolve_model_alias(model_id) == model_id


def test_alias_table_covers_only_answer_placeholder() -> None:
    assert set(SELF_HOSTED_ALIASES) == {'self_hosted/open_model_small'}


def test_provider_call_uses_routable_model_for_placeholder() -> None:
    model = {
        'model_id': 'self_hosted/open_model_small',
        'max_tokens': 100,
        'temperature': 0.0,
    }
    kwargs, _params = _build_provider_call(model, [{'role': 'user', 'content': 'hi'}], {}, 30.0)
    assert kwargs['model'] == TARGET


def test_provider_call_leaves_routable_model_unchanged() -> None:
    model = {
        'model_id': 'bedrock/us.anthropic.claude-sonnet-5-5',
        'max_tokens': 100,
        'temperature': 0.0,
    }
    kwargs, _params = _build_provider_call(model, [{'role': 'user', 'content': 'hi'}], {}, 30.0)
    assert kwargs['model'] == 'bedrock/us.anthropic.claude-sonnet-5-5'
