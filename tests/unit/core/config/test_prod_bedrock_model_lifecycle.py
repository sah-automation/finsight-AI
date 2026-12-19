"""Regression: production answer models must use active Bedrock inference profiles."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import yaml

from finsight.core.config import Environment, load_config, reset_config

if TYPE_CHECKING:
    from collections.abc import Iterable

CONFIG_DIR = Path(__file__).resolve().parents[4] / 'config'

# Bedrock model IDs retired by AWS (config switch guide: active models only).
EOL_BEDROCK_MODELS = frozenset(
    {
        'bedrock/anthropic.claude-3-5-sonnet-20241022-v2:0',
        'bedrock/anthropic.claude-3-7-sonnet-20250219-v1:0',
        'bedrock/anthropic.claude-3-haiku-20240307-v1:0',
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
def prod_answer_models(monkeypatch: pytest.MonkeyPatch) -> Iterable[str]:
    """Load the real production config through the validating loader."""
    reset_config()
    for key, value in PROD_ENV_VALUES.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv('ENVIRONMENT', raising=False)
    try:
        config = load_config(Environment.PRODUCTION)
        answer = config.models.answer
        yield [
            answer.primary,
            *answer.primary_fallbacks,
            answer.cheap,
            *answer.cheap_fallbacks,
        ]
    finally:
        reset_config()


def _approved_model_ids() -> set[str]:
    schema = yaml.safe_load((CONFIG_DIR / 'schema.yaml').read_text())
    return {str(item['model_id']) for item in schema['models']['approved_models']}


def _priced_model_ids() -> set[str]:
    prices = yaml.safe_load((CONFIG_DIR / 'prices.yaml').read_text())
    return {str(name) for name in prices['llm_models']}


class TestProductionBedrockModelLifecycle:
    def test_prod_answer_chain_excludes_eol_bedrock_models(
        self, prod_answer_models: Iterable[str]
    ) -> None:
        chain = list(prod_answer_models)
        assert not EOL_BEDROCK_MODELS.intersection(chain)

    def test_prod_answer_chain_uses_active_bedrock_profiles(
        self, prod_answer_models: Iterable[str]
    ) -> None:
        chain = list(prod_answer_models)
        assert ACTIVE_BEDROCK_MODELS.issubset(chain)

    def test_eol_models_removed_from_approved_and_price_catalogs(self) -> None:
        assert not EOL_BEDROCK_MODELS.intersection(_approved_model_ids())
        assert not EOL_BEDROCK_MODELS.intersection(_priced_model_ids())

    def test_active_models_are_approved_and_priced(self) -> None:
        assert ACTIVE_BEDROCK_MODELS.issubset(_approved_model_ids())
        assert ACTIVE_BEDROCK_MODELS.issubset(_priced_model_ids())

    def test_prod_chains_contain_no_unroutable_placeholder_models(
        self, prod_answer_models: Iterable[str]
    ) -> None:
        """The ``self_hosted/`` placeholder is not a routable litellm model.

        litellm rejects it with ``LLM Provider NOT provided`` (observed in prod
        gateway logs, Dec 2026), so a chain ending in the placeholder has no
        working last-resort fallback. Every prod chain model must be routable.
        """
        chain = list(prod_answer_models)
        placeholders = [model for model in chain if model.startswith('self_hosted/')]
        assert not placeholders, f'unroutable placeholder models in prod chains: {placeholders}'
