"""Regression: production answer models must use active Bedrock inference profiles."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import yaml

from finsight.adapters.llm._self_hosted_alias import SELF_HOSTED_ALIASES
from finsight.core.config import Config, Environment, load_config, reset_config

if TYPE_CHECKING:
    from collections.abc import Iterable

CONFIG_DIR = Path(__file__).resolve().parents[4] / 'config'

# Bedrock model IDs retired by AWS (config switch guide: active models only).
EOL_BEDROCK_MODELS = frozenset(
    {
        'bedrock/anthropic.claude-3-5-sonnet-20241022-v2:0',
        'bedrock/anthropic.claude-3-7-sonnet-20250219-v1:0',
        'bedrock/anthropic.claude-3-haiku-20240307-v1:0',
        # Confirmed retired via prod gateway call (Dec 2026):
        # "This model version has reached the end of its life."
        'bedrock/anthropic.claude-3-5-haiku-20241022-v1:0',
    }
)

# Geo inference profiles for us-east-1 with an Active AWS lifecycle.
ACTIVE_BEDROCK_MODELS = frozenset(
    {
        'bedrock/us.anthropic.claude-sonnet-5-5',
        'bedrock/us.anthropic.claude-sonnet-4-6',
        'bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0',
    }
)

PROD_ENV_VALUES = {
    'ANSWER_CACHE_TABLE': 'answers',
    'AWS_REGION': 'us-east-1',
    'BACKUPS_BUCKET': 'backups',
    'BILLING_EXPORT_BUCKET': 'billing',
    'COGNITO_CLIENT_ID': 'test-client',
    'COGNITO_USER_POOL_ID': 'test-pool',
    'DLQ_URL': 'https://sqs.test/dlq',
    'DOCUMENTS_BUCKET': 'documents',
    'INGESTION_QUEUE_URL': 'https://sqs.test/ingest',
    'METERING_TABLE': 'metering',
    'OTLP_ENDPOINT': 'http://localhost:4317',
    'OTLP_HEADERS': '{Authorization: Bearer test}',
    'REPORTS_BUCKET': 'reports',
    'REPORTS_QUEUE_URL': 'https://sqs.test/reports',
    'REPROCESSING_QUEUE_URL': 'https://sqs.test/reprocessing',
    'ROLE_CACHE_TABLE': 'roles',
    'SOURCE_VIEWER_SIGNING_KEY': 'test-signing-key',  # pragma: allowlist secret
    'VECTOR_DB_HOST': 'localhost',
    'VECTOR_DB_NAME': 'test',
    'VECTOR_DB_PASSWORD': 'test',  # pragma: allowlist secret
    'VECTOR_DB_USER': 'test',
}


@pytest.fixture
def prod_config(monkeypatch: pytest.MonkeyPatch) -> Iterable[Config]:
    """Load the real production config through the validating loader."""
    reset_config()
    for key, value in PROD_ENV_VALUES.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv('ENVIRONMENT', raising=False)
    try:
        yield load_config(Environment.PRODUCTION)
    finally:
        reset_config()


@pytest.fixture
def prod_answer_models(prod_config: Config) -> dict[str, list[str]]:
    answer = prod_config.models.answer
    return {
        'primary': [answer.primary, *answer.primary_fallbacks],
        'cheap': [answer.cheap, *answer.cheap_fallbacks],
    }


def _approved_model_ids() -> set[str]:
    schema = yaml.safe_load((CONFIG_DIR / 'schema.yaml').read_text())
    return {str(item['model_id']) for item in schema['models']['approved_models']}


def _priced_model_ids() -> set[str]:
    prices = yaml.safe_load((CONFIG_DIR / 'prices.yaml').read_text())
    return {str(name) for name in prices['llm_models']}


class TestProductionBedrockModelLifecycle:
    def test_prod_answer_chain_excludes_eol_bedrock_models(
        self, prod_answer_models: Iterable[dict[str, list[str]]]
    ) -> None:
        chain = [model for models in prod_answer_models.values() for model in models]
        assert not EOL_BEDROCK_MODELS.intersection(chain)

    def test_prod_answer_chain_uses_active_bedrock_profiles(
        self, prod_answer_models: Iterable[dict[str, list[str]]]
    ) -> None:
        chain = [model for models in prod_answer_models.values() for model in models]
        assert ACTIVE_BEDROCK_MODELS.issubset(chain)

    def test_eol_models_removed_from_approved_and_price_catalogs(self) -> None:
        assert not EOL_BEDROCK_MODELS.intersection(_approved_model_ids())
        assert not EOL_BEDROCK_MODELS.intersection(_priced_model_ids())

    def test_active_models_are_approved_and_priced(self) -> None:
        assert ACTIVE_BEDROCK_MODELS.issubset(_approved_model_ids())
        assert ACTIVE_BEDROCK_MODELS.issubset(_priced_model_ids())

    def test_prod_chain_placeholders_resolve_to_routable_models(
        self, prod_answer_models: Iterable[dict[str, list[str]]]
    ) -> None:
        """``self_hosted/`` placeholders must map to routable, approved models.

        The config-switch guide mandates the self-hosted fallback-3 string, but
        no self-hosted server exists in this deployment: litellm rejects the
        placeholder with ``LLM Provider NOT provided`` (prod gateway logs,
        Dec 2026). The LLM adapter aliases the placeholder to a routable
        in-region model (``_self_hosted_alias.py``). The alias target must be
        distinct within the primary chain; the cheap chain knowingly reuses its
        fallback 1 (no fourth approved active chat model exists — documented in
        phase1_as_built_deviations.md).
        """
        approved = _approved_model_ids()
        priced = _priced_model_ids()
        for chain_name, chain in prod_answer_models.items():
            placeholders = [model for model in chain if model.startswith('self_hosted/')]
            assert placeholders, f'{chain_name} chain no longer uses the self-hosted placeholder'
            for placeholder in placeholders:
                target = SELF_HOSTED_ALIASES.get(placeholder)
                assert target, f'no routable alias for placeholder {placeholder}'
                assert target in approved, f'alias target {target} is not approved'
                assert target in priced, f'alias target {target} is not priced'
                assert target not in EOL_BEDROCK_MODELS, f'alias target {target} is EOL'
                if chain_name == 'primary':
                    others = [model for model in chain if model != placeholder]
                    assert target not in others, (
                        f'alias target {target} collides with a primary chain model'
                    )


class TestProdEvidenceThresholds:
    def test_prod_evidence_thresholds_calibrated_for_rerank_fallback(
        self, prod_config: Config
    ) -> None:
        """Prod evidence gate thresholds must be 0.15 while the reranker is down.

        Measured from prod traces (``gen_ai.rerank.candidates``, Dec 2026) with
        the Cohere reranker unavailable (Marketplace subscription blocked by an
        account billing issue), so the evidence check runs on the fallback
        path and compares against ``evidence_min_search_score`` (0.50 by
        schema default):

        - "What is the total on invoice INV-2026-0912?": best fused score
          0.2118 (vector 0.3014, keyword 0.0028).
        - "Why did margins fall in Q3?": best fused score 0.2968
          (vector 0.4240, keyword 0.0000).

        Both answerable questions sit far below 0.50, so the gate returned
        "insufficient data" for every question. Lowering both thresholds to
        0.15 (config validation couples them:
        ``evidence_min_search_score >= evidence_min_score``) lets them pass
        while staying well above the ~0.01-0.10 irrelevant-candidate band.
        Golden-set no-answer questions return zero candidates, so they keep
        failing with ``no_evidence`` regardless of the threshold.

        Restore the schema defaults (0.30/0.50) once the reranker works again
        and scores are re-measured (config switch guide section 5.24).
        """
        retrieval = prod_config.retrieval
        assert retrieval.evidence_min_score == 0.15
        assert retrieval.evidence_min_search_score == 0.15
