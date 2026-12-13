"""Lambda sizing is CDK environment config, not application config (ADR-0002).

The compute and ingestion stacks read ``lambda.*`` from
``infra/cdk/config/envs.yaml`` through ``stacks.env_config``. The application
``Config`` model forbids a ``lambda`` YAML block (the typed field is
``lambda_``), so these values must never live in ``config/schema.yaml``.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from stacks.env_config import LambdaSizingConfig, load_env_config, load_lambda_sizing

ENVIRONMENTS = ('dev', 'staging', 'prod')

FUNCTION_SECTIONS = (
    'api',
    'gateway',
    'ingestion',
    'ingestion_starter',
)


def _sizing(env_name: str) -> LambdaSizingConfig:
    return load_lambda_sizing(env_name)


def _dev_config() -> dict[str, Any]:
    return copy.deepcopy(load_env_config('dev'))


def test_every_environment_configures_lambda_sizing() -> None:
    for env_name in ENVIRONMENTS:
        sizing = _sizing(env_name)

        for section in FUNCTION_SECTIONS:
            function = getattr(sizing, section)
            assert function.memory_mb > 0
            assert function.timeout_seconds > 0

        assert sizing.step_functions.task_timeout_seconds > 0
        assert sizing.step_functions.dlq_timeout_seconds > 0
        assert sizing.step_functions.max_attempts >= 1
        assert sizing.step_functions.interval_seconds > 0
        assert sizing.step_functions.backoff_rate >= 1

        assert sizing.sqs_trigger.batch_size >= 1
        assert sizing.sqs_trigger.max_batching_window_seconds >= 0
        assert sizing.sqs_trigger.max_receive_count >= 1


def test_missing_lambda_section_fails_loudly() -> None:
    config = _dev_config()
    config.pop('lambda')

    with pytest.raises(ValueError, match='missing a lambda sizing section'):
        load_lambda_sizing('dev', config=config)


def test_unknown_lambda_key_fails_loudly() -> None:
    config = _dev_config()
    config['lambda']['api']['memory_mb_typo'] = 1024

    with pytest.raises(ValueError, match='unknown key'):
        load_lambda_sizing('dev', config=config)


def test_missing_function_section_fails_loudly() -> None:
    config = _dev_config()
    config['lambda'].pop('gateway')

    with pytest.raises(ValueError, match='missing key'):
        load_lambda_sizing('dev', config=config)


def test_non_positive_memory_fails_loudly() -> None:
    config = _dev_config()
    config['lambda']['api']['memory_mb'] = 0

    with pytest.raises(ValueError, match='must be >= 1'):
        load_lambda_sizing('dev', config=config)


def test_application_schema_does_not_declare_the_cdk_lambda_section() -> None:
    schema_path = Path(__file__).resolve().parents[3] / 'config' / 'schema.yaml'
    schema = yaml.safe_load(schema_path.read_text(encoding='utf-8'))

    assert 'lambda' not in schema, (
        'config/schema.yaml must not declare a lambda block: the application '
        'Config model rejects it and Lambda sizing belongs in '
        'infra/cdk/config/envs.yaml'
    )
