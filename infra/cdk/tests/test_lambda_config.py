"""Lambda sizing is CDK environment config, not application config (ADR-0002).

The compute and ingestion stacks read ``lambda.*`` from
``infra/cdk/config/envs.yaml`` through ``stacks.env_config``. The application
``Config`` model forbids a ``lambda`` YAML block (the typed field is
``lambda_``), so these values must never live in ``config/schema.yaml``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from stacks.env_config import load_env_config

ENVIRONMENTS = ('dev', 'staging', 'prod')

FUNCTION_SECTIONS = (
    'api',
    'gateway',
    'ingestion',
    'ingestion_starter',
)


def _lambda_config(env_name: str) -> dict[str, Any]:
    config = load_env_config(env_name)
    assert 'lambda' in config, f'{env_name} is missing the lambda sizing section'
    return config['lambda']


def test_every_environment_configures_lambda_sizing() -> None:
    for env_name in ENVIRONMENTS:
        lambda_config = _lambda_config(env_name)

        for section in FUNCTION_SECTIONS:
            assert section in lambda_config, f'{env_name} is missing lambda.{section}'
            assert lambda_config[section]['memory_mb'] > 0
            assert lambda_config[section]['timeout_seconds'] > 0

        assert lambda_config['step_functions']['task_timeout_seconds'] > 0
        assert lambda_config['step_functions']['dlq_timeout_seconds'] > 0
        assert lambda_config['step_functions']['max_attempts'] >= 1
        assert lambda_config['step_functions']['interval_seconds'] > 0
        assert lambda_config['step_functions']['backoff_rate'] >= 1

        sqs_trigger = lambda_config['sqs_trigger']
        assert sqs_trigger['batch_size'] >= 1
        assert sqs_trigger['max_batching_window_seconds'] >= 0


def test_application_schema_does_not_declare_the_cdk_lambda_section() -> None:
    schema_path = Path(__file__).resolve().parents[3] / 'config' / 'schema.yaml'
    schema = yaml.safe_load(schema_path.read_text(encoding='utf-8'))

    assert 'lambda' not in schema, (
        'config/schema.yaml must not declare a lambda block: the application '
        'Config model rejects it and Lambda sizing belongs in '
        'infra/cdk/config/envs.yaml'
    )
