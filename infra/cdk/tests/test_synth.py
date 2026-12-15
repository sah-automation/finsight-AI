"""Smoke tests for the CDK app.

Requires the CDK dependencies in ``infra/cdk/requirements.txt``. CI runs this
in the ``infra-synth`` job; it is outside the root ``tests`` tree, so it does
not run in the main test suite.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CDK_DIR = Path(__file__).resolve().parents[1]


def test_explicit_missing_lambda_zip_fails_loudly(tmp_path: Path) -> None:
    """An explicitly-set LAMBDA_ZIP that does not exist aborts synthesis.

    ``cdk deploy`` re-runs the app (cdk.json), so a wrong LAMBDA_ZIP there
    would otherwise silently deploy the raise-at-import placeholder code.
    """
    outdir = tmp_path / 'cdk.out'
    env = os.environ.copy()
    env['CDK_OUTDIR'] = str(outdir)
    env['JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION'] = '1'
    env['CDK_DEFAULT_ACCOUNT'] = '123456789012'
    env['CDK_DEFAULT_REGION'] = 'us-east-1'
    env['LAMBDA_ZIP'] = str(tmp_path / 'does-not-exist.zip')

    result = subprocess.run(
        [sys.executable, '-m', 'app.app'],
        cwd=CDK_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert 'LAMBDA_ZIP' in (result.stderr + result.stdout)


def test_synth_writes_every_stack(tmp_path: Path) -> None:
    """`python -m app.app` synthesizes the dev pilot stacks (no Network stack)."""
    outdir = tmp_path / 'cdk.out'
    env = os.environ.copy()
    env['CDK_OUTDIR'] = str(outdir)
    env['JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION'] = '1'
    env.pop('CDK_DEFAULT_ACCOUNT', None)
    env.pop('CDK_DEFAULT_REGION', None)

    result = subprocess.run(
        [sys.executable, '-m', 'app.app'],
        cwd=CDK_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    manifest = json.loads((outdir / 'manifest.json').read_text(encoding='utf-8'))
    stack_names = {
        artifact['displayName']
        for artifact in manifest['artifacts'].values()
        if artifact.get('type') == 'aws:cloudformation:stack'
    }
    expected = {
        'FinSight-dev-Data',
        'FinSight-dev-Messaging',
        'FinSight-dev-Auth',
        'FinSight-dev-ApiGateway',
        'FinSight-dev-Compute',
        'FinSight-dev-Observability',
    }
    assert expected <= stack_names


def test_synth_rejects_unknown_environment(tmp_path: Path) -> None:
    """An environment missing from config/envs.yaml fails loudly."""
    env = os.environ.copy()
    env['CDK_OUTDIR'] = str(tmp_path / 'cdk.out')
    env['CDK_ENV'] = 'nope'
    env['JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION'] = '1'

    result = subprocess.run(
        [sys.executable, '-m', 'app.app'],
        cwd=CDK_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert 'Unknown environment' in result.stderr


def test_synth_wires_cognito_config_into_ingestion_workers(tmp_path: Path) -> None:
    """The app passes the auth stack to IngestionComputeStack for config loading."""
    outdir = tmp_path / 'cdk.out'
    env = os.environ.copy()
    env['CDK_OUTDIR'] = str(outdir)
    env['JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION'] = '1'
    env.pop('CDK_DEFAULT_ACCOUNT', None)
    env.pop('CDK_DEFAULT_REGION', None)

    result = subprocess.run(
        [sys.executable, '-m', 'app.app'],
        cwd=CDK_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    template = json.loads(
        (outdir / 'FinSight-dev-IngestionCompute.template.json').read_text(encoding='utf-8')
    )
    suffixes = ('scan', 'read', 'chunk', 'delta', 'embed', 'save', 'cascade', 'cache')
    task_functions = [
        resource
        for resource in template['Resources'].values()
        if resource.get('Type') == 'AWS::Lambda::Function'
        and resource.get('Properties', {}).get('FunctionName', '').endswith(suffixes)
    ]
    assert len(task_functions) == len(suffixes)
    for resource in task_functions:
        variables = resource['Properties']['Environment']['Variables']
        assert variables['COGNITO_USER_POOL_ID']
        assert variables['COGNITO_CLIENT_ID']
        assert variables['MODEL_GATEWAY_URL']
