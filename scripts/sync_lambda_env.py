#!/usr/bin/env python3
"""Inject secret-backed runtime environment variables into Lambda functions.

CDK must not own secret values: the Neon database URL, the model-gateway
master key, and the source-viewer signing key are SecureStrings in SSM and
never flow through CDK synthesis, GitHub secrets, or workflow logs. Because
``update-function-configuration`` during a CDK deploy resets the function's
environment to the CDK-owned set, this script re-injects the secret-backed
variables after every deploy:

1. ``/finsight/{env}/neon/database_url`` → ``VECTOR_DB_*`` (the same parsing
   the migration script uses, matching the config loader's expectations).
2. ``/finsight/{env}/model_gateway_master_key`` → ``MODEL_GATEWAY_AUTH_TOKEN``
   (the bearer defense-in-depth token for the remote model gateway).
3. ``/finsight/{env}/source_viewer_signing_key`` → ``SOURCE_VIEWER_SIGNING_KEY``
   (required by the config loader's ``documents`` section).

For the model gateway (``--target gateway``) the provider API keys are
synced from ``/finsight/{env}/<provider>_api_key`` into the conventional
litellm environment variables (``GROQ_API_KEY``, ``GEMINI_API_KEY``, ...).
Missing parameters are skipped so a subset of providers can be configured.

For the auth triggers (``--target auth_triggers``) the whole database
configuration is synced from the Neon connection string: ``DB_HOST``,
``DB_PORT``, ``DB_NAME``, ``DB_USER``, ``DB_PASSWORD`` and ``DB_SSL_MODE`` for
both the pre-sign-up and post-confirmation functions. The stack deliberately
does not resolve any of these itself, because the only provisioned parameter is
the single connection string and a CDK deploy would otherwise fail (or reset
the injected values).

For the ingestion workers (``--target ingestion``) the same secret-backed
variables as the API are synced into every Step Functions task Lambda. Those
functions load the same application config and must resolve the Neon and
signing-key placeholders before any ingestion step can run. The deployed
gateway function URL is also injected because prod uses the remote gateway
transport.

Existing environment variables (CDK-managed buckets, tables, queues, Cognito
ids) are preserved — only the secret-backed keys are added or overwritten.

Usage:
    uv run python scripts/sync_lambda_env.py --environment prod --region us-east-1
    uv run python scripts/sync_lambda_env.py \
        --environment prod --region us-east-1 --target gateway
    uv run python scripts/sync_lambda_env.py \
        --environment prod --region us-east-1 --target auth_triggers
    uv run python scripts/sync_lambda_env.py \
        --environment prod --region us-east-1 --target ingestion
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import boto3  # type: ignore[import-untyped]

# ``scripts/`` is not a package: running this file puts it on sys.path[0],
# but importing it via importlib (as the tests do) needs the explicit entry.
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# Reuse the shared Neon URL parser so both deploy entrypoints (migration and
# env sync) decompose the SSM-stored connection string identically.
from neon_connection import (  # noqa: E402
    build_vector_db_env,
    parse_database_url,
)

NEON_PARAMETER_PATTERN = '/finsight/{env}/neon/database_url'
MASTER_KEY_PARAMETER_PATTERN = '/finsight/{env}/model_gateway_master_key'
SIGNING_KEY_PARAMETER_PATTERN = '/finsight/{env}/source_viewer_signing_key'

# LLM provider API keys for the model gateway. litellm reads these from the
# process environment under the conventional names; the gateway Lambda needs
# them because CDK never owns secret values. Optional: the owner may only
# configure a subset of providers, so missing parameters are skipped (with a
# warning) rather than aborting the sync.
GATEWAY_PROVIDER_PARAMETERS: dict[str, str] = {
    '/finsight/{env}/groq_api_key': 'GROQ_API_KEY',  # pragma: allowlist secret
    '/finsight/{env}/gemini_api_key': 'GEMINI_API_KEY',  # pragma: allowlist secret
    '/finsight/{env}/nvidia_nim_api_key': 'NVIDIA_NIM_API_KEY',  # pragma: allowlist secret
    '/finsight/{env}/cohere_api_key': 'COHERE_API_KEY',  # pragma: allowlist secret
    '/finsight/{env}/nvidia_api_key': 'NVIDIA_API_KEY',  # pragma: allowlist secret
}

# A scaffold value would make every gateway call fail with 401 while
# looking "configured"; the real key is set in SSM by the owner step.
PLACEHOLDER_MASTER_KEY = 'PLACEHOLDER_REPLACE_AT_DEPLOY'

ParameterFetcher = Callable[[str, str], str]


def vector_db_vars(database_url: str) -> dict[str, str]:
    """Build the VECTOR_DB_* variables from the Neon connection string."""
    return build_vector_db_env(parse_database_url(database_url))


def default_function_name(env: str) -> str:
    """Mirror the compute stack's API function naming."""
    return f'finsight-{env}-api'


def default_gateway_function_name(env: str) -> str:
    """Mirror the compute stack's gateway function naming."""
    return f'finsight-{env}-gateway'


def default_auth_trigger_function_names(env: str) -> tuple[str, str]:
    """Return the pre-sign-up and post-confirmation function names."""
    return (
        f'finsight-{env}-pre-sign-up',
        f'finsight-{env}-post-confirmation',
    )


def default_ingestion_function_names(env: str) -> tuple[str, ...]:
    """Return the eight Step Functions task Lambda names from IngestionComputeStack."""
    return tuple(
        f'finsight-{env}-{suffix}'
        for suffix in ('scan', 'read', 'chunk', 'delta', 'embed', 'save', 'cascade', 'cache')
    )


def gateway_lambda_env_vars(fetch: ParameterFetcher, env: str, region: str) -> dict[str, str]:
    """Resolve the LLM provider API keys the gateway Lambda needs.

    Each provider key is optional: a missing SSM parameter is skipped with a
    warning rather than aborting the sync, so the owner can configure a subset
    of providers. A present-but-empty value is also skipped.
    """
    env_vars: dict[str, str] = {}
    for param_pattern, env_var in GATEWAY_PROVIDER_PARAMETERS.items():
        param_name = param_pattern.format(env=env)
        try:
            value = fetch(param_name, region)
        except Exception:  # noqa: BLE001 - missing/permission errors are non-fatal here
            print(f'  (skipped {env_var}: {param_name} not found in SSM)')
            continue
        if value and value.strip():
            env_vars[env_var] = value.strip()
        else:
            print(f'  (skipped {env_var}: {param_name} is empty)')
    return env_vars


def fetch_parameter(parameter_name: str, region: str) -> str:
    """Retrieve a SecureString parameter from SSM Parameter Store."""
    client = boto3.client('ssm', region_name=region)
    response = client.get_parameter(Name=parameter_name, WithDecryption=True)
    return response['Parameter']['Value']  # type: ignore[no-any-return]


def fetch_gateway_url(function_name: str, region: str) -> str:
    """Read the deployed gateway function URL for remote_gateway callers."""
    client = boto3.client('lambda', region_name=region)
    response = client.get_function_url_config(FunctionName=function_name)
    return response['FunctionUrl']  # type: ignore[no-any-return]


def lambda_env_vars(fetch: ParameterFetcher, env: str, region: str) -> dict[str, str]:
    """Resolve every secret-backed variable the API Lambda needs.

    Raises if any backing parameter is missing — a partial injection would
    leave the function broken in a way that is hard to diagnose later.
    """
    database_url = fetch(NEON_PARAMETER_PATTERN.format(env=env), region)
    master_key = fetch(MASTER_KEY_PARAMETER_PATTERN.format(env=env), region)
    if master_key == PLACEHOLDER_MASTER_KEY:
        raise RuntimeError(
            f'SSM parameter {MASTER_KEY_PARAMETER_PATTERN.format(env=env)} still holds '
            f'the CDK scaffold placeholder. Set the real master key first: '
            f'aws ssm put-parameter --name {MASTER_KEY_PARAMETER_PATTERN.format(env=env)} '
            f'--type SecureString --value <generated-key> --overwrite'
        )
    signing_key = fetch(SIGNING_KEY_PARAMETER_PATTERN.format(env=env), region)

    env_vars = vector_db_vars(database_url)
    env_vars['MODEL_GATEWAY_AUTH_TOKEN'] = master_key
    env_vars['SOURCE_VIEWER_SIGNING_KEY'] = signing_key
    return env_vars


def auth_trigger_env_vars(fetch: ParameterFetcher, env: str, region: str) -> dict[str, str]:
    """Resolve the database environment the auth trigger Lambdas need.

    The single provisioned parameter is the Neon connection string; every
    ``DB_*`` variable is decomposed from it here. CDK does not set these (there
    are no ``/neon/host``, ``/neon/database`` or ``/neon/user`` parameters), and
    this injection re-runs after every deploy because a CDK deploy resets the
    function environment.

    Raises if the backing parameter is missing.
    """
    database_url = fetch(NEON_PARAMETER_PATTERN.format(env=env), region)
    config = parse_database_url(database_url)
    return {
        'DB_HOST': config.host,
        'DB_PORT': str(config.port),
        'DB_NAME': config.database,
        'DB_USER': config.username,
        'DB_PASSWORD': config.password,
        'DB_SSL_MODE': config.sslmode,
    }


def merge_lambda_env(existing: dict[str, str], synced: dict[str, str]) -> dict[str, str]:
    """Merge secret-backed variables into the function's current environment.

    CDK-managed variables are preserved; synced variables win on conflict
    (they carry the live SSM values).
    """
    merged = dict(existing)
    merged.update(synced)
    return merged


def sync_lambda_env(function_name: str, env_vars: dict[str, str], region: str) -> None:
    """Apply the merged environment to the deployed Lambda function."""
    client = boto3.client('lambda', region_name=region)
    config = client.get_function_configuration(FunctionName=function_name)
    existing = config.get('Environment', {}).get('Variables', {}) or {}

    merged = merge_lambda_env(existing, env_vars)

    client.update_function_configuration(
        FunctionName=function_name,
        Environment={'Variables': merged},
    )
    print(
        f'✓ Synced {len(env_vars)} secret-backed environment variables into '
        f'{function_name} ({len(merged)} total; secrets never logged)'
    )


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and sync the deployed function's environment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--environment',
        required=True,
        help='CDK environment name (e.g. prod)',
    )
    parser.add_argument(
        '--region',
        required=True,
        help='AWS region (from AWS_REGION env var)',
    )
    parser.add_argument(
        '--target',
        choices=('api', 'gateway', 'auth_triggers', 'ingestion'),
        default='api',
        help=(
            'Which Lambda function(s) to sync: "api" (default), "gateway", '
            '"auth_triggers", or "ingestion".'
        ),
    )
    parser.add_argument(
        '--function-name',
        help='Override the target function name (for api/gateway targets only).',
    )
    args = parser.parse_args(argv)

    if args.target == 'gateway':
        function_name = args.function_name or default_gateway_function_name(args.environment)
        print(f'🔐 Resolving provider API keys for {args.environment} from SSM')
        env_vars = gateway_lambda_env_vars(
            fetch=fetch_parameter, env=args.environment, region=args.region
        )
        if not env_vars:
            print('⚠️  No provider API keys found in SSM; gateway will run without them.')
        sync_lambda_env(function_name, env_vars, args.region)
        print(f'✓ Environment sync complete for {function_name} in {args.region}')
        return 0

    if args.target == 'auth_triggers':
        pre_signup_name, post_confirmation_name = default_auth_trigger_function_names(
            args.environment
        )
        if args.function_name:
            # Allow overriding both with a comma-separated list
            names = args.function_name.split(',')
            expected_trigger_count = 2
            if len(names) == expected_trigger_count:
                pre_signup_name, post_confirmation_name = names[0].strip(), names[1].strip()
        print(f'🔐 Resolving database password for {args.environment} auth triggers from SSM')
        env_vars = auth_trigger_env_vars(
            fetch=fetch_parameter, env=args.environment, region=args.region
        )
        sync_lambda_env(pre_signup_name, env_vars, args.region)
        sync_lambda_env(post_confirmation_name, env_vars, args.region)
        print(f'✓ Environment sync complete for auth triggers in {args.region}')
        return 0

    if args.target == 'ingestion':
        function_names = default_ingestion_function_names(args.environment)
        print(f'🔐 Resolving ingestion worker secrets for {args.environment} from SSM')
        env_vars = lambda_env_vars(fetch=fetch_parameter, env=args.environment, region=args.region)
        gateway_name = f'finsight-{args.environment}-gateway'
        env_vars['MODEL_GATEWAY_URL'] = fetch_gateway_url(gateway_name, args.region)
        for function_name in function_names:
            sync_lambda_env(function_name, env_vars, args.region)
        print(f'✓ Environment sync complete for {len(function_names)} ingestion workers')
        return 0

    function_name = args.function_name or default_function_name(args.environment)

    print(f'🔐 Resolving secret-backed variables for {args.environment} from SSM')
    env_vars = lambda_env_vars(fetch=fetch_parameter, env=args.environment, region=args.region)
    sync_lambda_env(function_name, env_vars, args.region)
    print(f'✓ Environment sync complete for {function_name} in {args.region}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
