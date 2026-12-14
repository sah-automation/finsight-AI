"""Single reader for ``infra/cdk/config/envs.yaml`` (ADR-0002).

Every stack that needs per-environment settings reads them through here so the
file path, YAML parsing, and fail-loudly error handling live in one place.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

ENVS_FILE = Path(__file__).resolve().parent.parent / 'config' / 'envs.yaml'

_ALERTS_KEYS = frozenset({'monthly_budget_usd', 'anomaly_threshold_usd', 'notification_email'})


@dataclass(frozen=True)
class AlertsConfig:
    """Billing guardrail settings for one environment.

    Money is carried as ``Decimal`` so the configured amount is never turned
    into a float on the way to AWS.
    """

    monthly_budget_usd: Decimal
    anomaly_threshold_usd: Decimal
    notification_email: str


def load_envs() -> dict[str, Any]:
    """Return every environment's settings keyed by CDK environment name."""
    loaded = yaml.safe_load(ENVS_FILE.read_text(encoding='utf-8')) or {}
    if not isinstance(loaded, dict):
        raise TypeError(f'{ENVS_FILE} must contain a mapping of environment names')
    return loaded


def load_env_config(env_name: str) -> dict[str, Any]:
    """Return one environment's settings, failing loudly on unknown names."""
    loaded = load_envs()
    if env_name not in loaded:
        raise ValueError(f'Unknown environment {env_name!r}; expected one of {sorted(loaded)}')
    config = loaded[env_name]
    if not isinstance(config, dict):
        raise TypeError(f'Environment {env_name!r} must be a mapping')
    return config


def load_billing_export_bucket(env_name: str, config: Mapping[str, Any] | None = None) -> str:
    """Return the existing billing export bucket name, failing loudly if absent."""
    env_config = load_env_config(env_name) if config is None else dict(config)
    bucket = env_config.get('billing_export_bucket')
    if not isinstance(bucket, str) or not bucket.strip():
        raise ValueError(
            f'Environment {env_name!r} is missing billing_export_bucket; '
            'the app config substitutes ${BILLING_EXPORT_BUCKET} at startup'
        )
    return bucket.strip()


def uses_remote_gateway(env_name: str, config: Mapping[str, Any] | None = None) -> bool:
    """Return True if the environment uses the remote model gateway (issue #330).

    The transport is configured via the app config's ``llm_transport`` switch.
    Only ``prod`` currently selects ``remote_gateway``; all others default to
    ``in_process``.
    """
    load_env_config(env_name) if config is None else dict(config)
    # The switch is in the app config, not the CDK env config. For synthesis we
    # infer from the environment name since the app config isn't available.
    # In production (env_name == 'prod') the app config selects remote_gateway.
    return env_name == 'prod'


def uses_bedrock(env_name: str, config: Mapping[str, Any] | None = None) -> bool:
    """Return True when this environment calls Amazon Bedrock models.

    The app config owns model selection, but IAM grants are synthesized from
    the CDK env config. This explicit flag keeps the two in sync without
    widening permissions for environments that use another provider.
    """
    env_config = load_env_config(env_name) if config is None else dict(config)
    enabled = env_config.get('bedrock', False)
    if not isinstance(enabled, bool):
        raise TypeError(f'Environment {env_name!r} bedrock flag must be a boolean, got {enabled!r}')
    return enabled


def uses_aurora_vpc(env_name: str, config: Mapping[str, Any] | None = None) -> bool:
    """Return True when the ``vector_store`` switch requires infrastructure VPC.

    ``neon_pgvector`` is the pilot path: Neon is a public service, so Lambdas
    stay outside a VPC and use Lambda-managed internet egress. That removes the
    need for a NAT gateway. ``aurora_pgvector`` keeps the VPC for the undeployed
    standard path. Unknown values fail loudly instead of silently adding cost.
    """
    env_config = load_env_config(env_name) if config is None else dict(config)
    vector_store = env_config.get('vector_store')
    if vector_store == 'neon_pgvector':
        return False
    if vector_store == 'aurora_pgvector':
        return True
    raise ValueError(
        f'Environment {env_name!r} has unknown vector_store {vector_store!r}; '
        'expected neon_pgvector or aurora_pgvector'
    )


def _read_amount(alerts: Mapping[str, Any], key: str, env_name: str) -> Decimal:
    raw = alerts.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise TypeError(f'Environment {env_name!r} alerts.{key} must be a number, got {raw!r}')
    try:
        amount = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(
            f'Environment {env_name!r} alerts.{key} must be a positive number, got {raw!r}'
        ) from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError(
            f'Environment {env_name!r} alerts.{key} must be a positive number, got {raw!r}'
        )
    return amount


def load_alerts_config(env_name: str, config: Mapping[str, Any] | None = None) -> AlertsConfig:
    """Return the billing-guardrail alerts settings for one environment.

    Fails loudly when the ``alerts`` section is missing, an unknown key is
    present, an amount is not a positive number, or the notification email is
    absent — a silent fallback here would drop spend guardrails without anyone
    noticing. The environment settings can be injected so callers (and tests)
    pass in what they need instead of reading a hidden global.
    """
    env_config = load_env_config(env_name) if config is None else dict(config)
    if 'alerts' not in env_config:
        raise ValueError(
            f'Environment {env_name!r} is missing an alerts section; '
            f'expected monthly_budget_usd, anomaly_threshold_usd and notification_email'
        )
    alerts = env_config['alerts']
    if not isinstance(alerts, Mapping):
        raise TypeError(
            f'Environment {env_name!r} alerts section must be a mapping, '
            f'got {type(alerts).__name__}'
        )
    unknown = sorted(set(alerts) - _ALERTS_KEYS)
    if unknown:
        raise ValueError(
            f'Environment {env_name!r} alerts section has unknown key(s) {unknown}; '
            f'expected only {sorted(_ALERTS_KEYS)}'
        )
    email = alerts.get('notification_email')
    if not isinstance(email, str) or not email.strip() or '@' not in email:
        raise ValueError(
            f'Environment {env_name!r} alerts.notification_email must be a '
            f'non-empty email address, got {email!r}'
        )
    return AlertsConfig(
        monthly_budget_usd=_read_amount(alerts, 'monthly_budget_usd', env_name),
        anomaly_threshold_usd=_read_amount(alerts, 'anomaly_threshold_usd', env_name),
        notification_email=email.strip(),
    )


_LAMBDA_FUNCTION_SECTIONS = frozenset({'api', 'gateway', 'ingestion', 'ingestion_starter'})
_LAMBDA_TOP_LEVEL_KEYS = _LAMBDA_FUNCTION_SECTIONS | {'step_functions', 'sqs_trigger'}
_LAMBDA_FUNCTION_KEYS = frozenset({'memory_mb', 'timeout_seconds'})
_STEP_FUNCTIONS_KEYS = frozenset(
    {
        'task_timeout_seconds',
        'dlq_timeout_seconds',
        'max_attempts',
        'interval_seconds',
        'backoff_rate',
    }
)
_SQS_TRIGGER_KEYS = frozenset({'batch_size', 'max_batching_window_seconds', 'max_receive_count'})


@dataclass(frozen=True)
class LambdaFunctionSizing:
    """Memory and timeout for one Lambda function type."""

    memory_mb: int
    timeout_seconds: int


@dataclass(frozen=True)
class StepFunctionsSizing:
    """Task and dead-letter timeouts plus the retry policy."""

    task_timeout_seconds: int
    dlq_timeout_seconds: int
    max_attempts: int
    interval_seconds: int
    backoff_rate: float


@dataclass(frozen=True)
class SqsTriggerSizing:
    """Event source mapping settings for the ingestion queue trigger.

    ``max_receive_count`` is applied to the ingestion queue's redrive policy.
    Lambda rejects ``MaximumRetryAttempts`` for SQS event source mappings, so
    the retry budget belongs to the queue rather than the trigger.
    """

    batch_size: int
    max_batching_window_seconds: int
    max_receive_count: int


@dataclass(frozen=True)
class LambdaSizingConfig:
    """Typed Lambda sizing for the CDK stacks (ADR-0002)."""

    api: LambdaFunctionSizing
    gateway: LambdaFunctionSizing
    ingestion: LambdaFunctionSizing
    ingestion_starter: LambdaFunctionSizing
    step_functions: StepFunctionsSizing
    sqs_trigger: SqsTriggerSizing


def _require_section(
    env_name: str, section: object, allowed: frozenset[str], path: str
) -> Mapping[str, Any]:
    if not isinstance(section, Mapping):
        raise TypeError(
            f'Environment {env_name!r} {path} must be a mapping, got {type(section).__name__}'
        )
    unknown = sorted(set(section) - allowed)
    if unknown:
        raise ValueError(
            f'Environment {env_name!r} {path} has unknown key(s) {unknown}; '
            f'expected only {sorted(allowed)}'
        )
    missing = sorted(allowed - set(section))
    if missing:
        raise ValueError(
            f'Environment {env_name!r} {path} is missing key(s) {missing}; '
            f'expected all of {sorted(allowed)}'
        )
    return section


def _read_int(env_name: str, section: Mapping[str, Any], key: str, path: str, minimum: int) -> int:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f'Environment {env_name!r} {path}.{key} must be an integer, got {value!r}')
    if value < minimum:
        raise ValueError(
            f'Environment {env_name!r} {path}.{key} must be >= {minimum}, got {value!r}'
        )
    return value


def _read_rate(
    env_name: str, section: Mapping[str, Any], key: str, path: str, minimum: float
) -> float:
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'Environment {env_name!r} {path}.{key} must be a number, got {value!r}')
    if value < minimum:
        raise ValueError(
            f'Environment {env_name!r} {path}.{key} must be >= {minimum}, got {value!r}'
        )
    return float(value)


def _read_function_sizing(
    env_name: str, section: Mapping[str, Any], path: str
) -> LambdaFunctionSizing:
    return LambdaFunctionSizing(
        memory_mb=_read_int(env_name, section, 'memory_mb', path, 1),
        timeout_seconds=_read_int(env_name, section, 'timeout_seconds', path, 1),
    )


def load_lambda_sizing(
    env_name: str, config: Mapping[str, Any] | None = None
) -> LambdaSizingConfig:
    """Return the typed Lambda sizing for one environment.

    Fails loudly when the ``lambda`` section is missing, a section is absent,
    an unknown key is present, or a value is out of range. A silent fallback
    here would deploy functions with hard-coded sizes instead of the reviewed
    config (Config Switch Guide §1 rule 4).
    """
    env_config = load_env_config(env_name) if config is None else dict(config)
    if 'lambda' not in env_config:
        raise ValueError(
            f'Environment {env_name!r} is missing a lambda sizing section; '
            f'expected {sorted(_LAMBDA_TOP_LEVEL_KEYS)}'
        )
    raw = _require_section(env_name, env_config['lambda'], _LAMBDA_TOP_LEVEL_KEYS, 'lambda')

    functions = {
        name: _read_function_sizing(
            env_name,
            _require_section(env_name, raw[name], _LAMBDA_FUNCTION_KEYS, f'lambda.{name}'),
            f'lambda.{name}',
        )
        for name in _LAMBDA_FUNCTION_SECTIONS
    }

    step_functions_section = _require_section(
        env_name, raw['step_functions'], _STEP_FUNCTIONS_KEYS, 'lambda.step_functions'
    )
    sqs_trigger_section = _require_section(
        env_name, raw['sqs_trigger'], _SQS_TRIGGER_KEYS, 'lambda.sqs_trigger'
    )

    return LambdaSizingConfig(
        api=functions['api'],
        gateway=functions['gateway'],
        ingestion=functions['ingestion'],
        ingestion_starter=functions['ingestion_starter'],
        step_functions=StepFunctionsSizing(
            task_timeout_seconds=_read_int(
                env_name,
                step_functions_section,
                'task_timeout_seconds',
                'lambda.step_functions',
                1,
            ),
            dlq_timeout_seconds=_read_int(
                env_name,
                step_functions_section,
                'dlq_timeout_seconds',
                'lambda.step_functions',
                1,
            ),
            max_attempts=_read_int(
                env_name,
                step_functions_section,
                'max_attempts',
                'lambda.step_functions',
                1,
            ),
            interval_seconds=_read_int(
                env_name,
                step_functions_section,
                'interval_seconds',
                'lambda.step_functions',
                1,
            ),
            backoff_rate=_read_rate(
                env_name,
                step_functions_section,
                'backoff_rate',
                'lambda.step_functions',
                1,
            ),
        ),
        sqs_trigger=SqsTriggerSizing(
            batch_size=_read_int(
                env_name, sqs_trigger_section, 'batch_size', 'lambda.sqs_trigger', 1
            ),
            max_batching_window_seconds=_read_int(
                env_name,
                sqs_trigger_section,
                'max_batching_window_seconds',
                'lambda.sqs_trigger',
                0,
            ),
            max_receive_count=_read_int(
                env_name, sqs_trigger_section, 'max_receive_count', 'lambda.sqs_trigger', 1
            ),
        ),
    )
