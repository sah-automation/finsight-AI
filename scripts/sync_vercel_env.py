#!/usr/bin/env python3
"""Sync the closed set of web runtime values from SSM into Vercel.

Production Vercel deployment is sync-then-hook: a merge to ``main`` runs this
script, and only a successful sync is followed by the Deploy Hook. The script
reads a dedicated ``/finsight/{env}/web/`` SSM path containing exactly the allow-listed set
non-secret values, writes them as readable encrypted Config variables scoped to
``production``, and never prints a value.

Failure semantics (ADR-0015): "no partial sync" is not a Vercel transaction.
The script snapshots every currently production-scoped allow-listed value
before writing, validates that all desired values are readable, upserts
as one batch, and on any failure restores the snapshot for keys that were
written and deletes keys that did not exist before. The workflow must not fire
the Deploy Hook after a failed sync, which is what blocks the redeploy.

Usage:
    uv run python scripts/sync_vercel_env.py --environment prod --region us-east-1
    uv run python scripts/sync_vercel_env.py --check-preview-scope

Environment for the Vercel side: ``VERCEL_TOKEN``, ``VERCEL_PROJECT_ID`` and
optionally ``VERCEL_TEAM_ID``. AWS credentials come from the workflow OIDC role.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]
import httpx

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

VERCEL_API_URL = 'https://api.vercel.com'
HTTP_ERROR_THRESHOLD = 400
NO_CONTENT_STATUS = 204

WEB_ENV_KEYS: tuple[str, ...] = (
    'BACKEND_API_URL',
    'COGNITO_REGION',
    'COGNITO_USER_POOL_ID',
    'COGNITO_CLIENT_ID',
    'AWS_REGION',
    'SESSION_STORE',
    'SESSION_TABLE_NAME',
    'SESSION_COOKIE_SECURE',
    'WEB_SESSION_ROLE_ARN',
    'WEB_LOG_GROUP',
)
SSM_PATH_PATTERN = '/finsight/{env}/web/'
PRODUCTION_TARGET = 'production'
PREVIEW_TARGET = 'preview'
ENV_VAR_TYPE = 'encrypted'
SESSION_STORES = frozenset({'memory', 'dynamodb'})
BOOLEAN_VALUES = frozenset({'true', 'false'})
ROLE_ARN_PATTERN = re.compile(r'arn:aws[a-z-]*:iam::\d{12}:role/.+')

ParameterFetcher = Callable[[str], Mapping[str, str]]


class SyncError(RuntimeError):
    """The sync cannot proceed or failed and was compensated."""


class PartialSyncError(SyncError):
    """Vercel reported that some keys in the batch were not written."""

    def __init__(self, failed_keys: Sequence[str]) -> None:
        self.failed_keys = tuple(failed_keys)
        super().__init__(f'Vercel rejected batch keys: {", ".join(self.failed_keys)}')


class VercelEnvAPI(Protocol):
    """The Vercel operations the sync needs, injectable for tests."""

    def list_env_vars(self) -> list[dict[str, Any]]: ...

    def upsert_env_vars(self, entries: list[dict[str, Any]]) -> None: ...

    def delete_env_var(self, env_id: str) -> None: ...


def _require(value: str | None, key: str) -> str:
    if value is None or not value.strip():
        raise SyncError(f'Missing or empty required value: {key}')
    return value.strip()


def validate_web_env(values: Mapping[str, str]) -> dict[str, str]:
    """Validate exactly the allow-listed web values.

    Error messages name keys only; a rejected value is never printed.
    """
    unknown = sorted(set(values) - set(WEB_ENV_KEYS))
    if unknown:
        raise SyncError(f'Unexpected SSM web key(s): {", ".join(unknown)}')

    cleaned: dict[str, str] = {}
    for key in WEB_ENV_KEYS:
        cleaned[key] = _require(values.get(key), key)

    if not cleaned['BACKEND_API_URL'].startswith('https://'):
        raise SyncError('BACKEND_API_URL must be an https URL')
    if cleaned['SESSION_STORE'] not in SESSION_STORES:
        raise SyncError('SESSION_STORE must be memory or dynamodb')
    if cleaned['SESSION_COOKIE_SECURE'] not in BOOLEAN_VALUES:
        raise SyncError('SESSION_COOKIE_SECURE must be true or false')
    if not ROLE_ARN_PATTERN.fullmatch(cleaned['WEB_SESSION_ROLE_ARN']):
        raise SyncError('WEB_SESSION_ROLE_ARN must be an IAM role ARN')
    return cleaned


def load_web_env_from_ssm(fetch_parameters: ParameterFetcher, env: str) -> dict[str, str]:
    """Read the dedicated web SSM path and validate its closed key set."""
    path = SSM_PATH_PATTERN.format(env=env)
    parameters = fetch_parameters(path)
    values = {name.rsplit('/', 1)[-1]: value for name, value in parameters.items()}
    return validate_web_env(values)


def fetch_ssm_parameters(path: str, region: str) -> dict[str, str]:
    """Read every parameter directly under ``path`` (one level, decrypted)."""
    client = boto3.client('ssm', region_name=region)
    paginator = client.get_paginator('get_parameters_by_path')
    parameters: dict[str, str] = {}
    for page in paginator.paginate(Path=path, Recursive=False, WithDecryption=True):
        for parameter in page['Parameters']:
            parameters[parameter['Name']] = parameter['Value']
    return parameters


def _targets(item: Mapping[str, Any]) -> set[str]:
    target = item.get('target')
    if isinstance(target, str):
        return {target}
    if isinstance(target, (list, tuple)):
        return {str(entry) for entry in target}
    return set()


def snapshot_production_env(env_vars: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    """Snapshot every readable, production-scoped allow-listed value.

    A prior value that cannot be read fails before any write: compensation
    must never guess. Duplicate production entries for one key are ambiguous
    and therefore also fail.
    """
    snapshot: dict[str, dict[str, str]] = {}
    for item in env_vars:
        key = str(item.get('key') or '')
        if key not in WEB_ENV_KEYS or PRODUCTION_TARGET not in _targets(item):
            continue
        value = item.get('value')
        if value is None or not str(value).strip():
            raise SyncError(f'Cannot read the current production value for {key}')
        if key in snapshot:
            raise SyncError(f'Multiple production entries found for {key}')
        snapshot[key] = {'id': str(item.get('id') or ''), 'value': str(value)}
    return snapshot


def plan_changes(
    snapshot: Mapping[str, Mapping[str, str]], desired: Mapping[str, str]
) -> list[dict[str, Any]]:
    """Return only the allow-listed keys whose production value must change."""
    changes: list[dict[str, Any]] = []
    for key in WEB_ENV_KEYS:
        current = snapshot.get(key)
        if current is not None and current['value'] == desired[key]:
            continue
        changes.append(
            {
                'key': key,
                'value': desired[key],
                'type': ENV_VAR_TYPE,
                'target': [PRODUCTION_TARGET],
            }
        )
    return changes


def production_values(env_vars: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Readable production values used by the preview-scope assertion."""
    values: dict[str, str] = {}
    for item in env_vars:
        key = str(item.get('key') or '')
        if key not in WEB_ENV_KEYS or PRODUCTION_TARGET not in _targets(item):
            continue
        value = item.get('value')
        if value is not None and str(value).strip():
            values[key] = str(value)
    return values


def preview_scope_violations(
    env_vars: Sequence[Mapping[str, Any]], prod_values: Mapping[str, str]
) -> list[str]:
    """Return key names that leak a production value into preview scope.

    Values are compared in memory only; the returned strings are key names.
    An unreadable preview value fails because the assertion cannot be made.
    ``BACKEND_API_URL`` must never exist in preview scope at all.
    """
    violations: set[str] = set()
    for item in env_vars:
        key = str(item.get('key') or '')
        if key not in WEB_ENV_KEYS or PREVIEW_TARGET not in _targets(item):
            continue
        value = item.get('value')
        if value is None or not str(value).strip():
            violations.add(f'{key} (unreadable preview value)')
            continue
        if key == 'BACKEND_API_URL':
            violations.add(key)
            continue
        production = prod_values.get(key)
        if production is not None and production == str(value):
            violations.add(key)
    return sorted(violations)


def _compensate(
    client: VercelEnvAPI,
    snapshot: Mapping[str, Mapping[str, str]],
    attempted_keys: Sequence[str],
) -> list[str]:
    """Restore prior values and delete newly created keys, best effort.

    Restoring a snapshot value never asks the API what exists, so it still runs
    when the post-failure listing is unavailable. Only deleting a key that did
    not exist before needs that listing; if it fails, those keys are reported.
    """
    failures: list[str] = []
    by_key: dict[str, list[str]] = {}
    try:
        for item in client.list_env_vars():
            key = str(item.get('key') or '')
            env_id = str(item.get('id') or '')
            if key in attempted_keys and env_id and PRODUCTION_TARGET in _targets(item):
                by_key.setdefault(key, []).append(env_id)
    except Exception:  # noqa: BLE001 - snapshot restores still run below
        failures.extend(key for key in attempted_keys if key not in snapshot)

    for key in attempted_keys:
        try:
            if key in snapshot:
                client.upsert_env_vars(
                    [
                        {
                            'key': key,
                            'value': snapshot[key]['value'],
                            'type': ENV_VAR_TYPE,
                            'target': [PRODUCTION_TARGET],
                        }
                    ]
                )
                continue
            for env_id in by_key.get(key, []):
                client.delete_env_var(env_id)
        except Exception:  # noqa: BLE001 - compensation continues for other keys
            failures.append(key)
    return list(dict.fromkeys(failures))


def sync_vercel_env(
    desired: Mapping[str, str],
    client: VercelEnvAPI,
    alert: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Snapshot, upsert as one batch, and compensate on any failure."""
    validated = validate_web_env(desired)
    snapshot = snapshot_production_env(client.list_env_vars())
    changes = plan_changes(snapshot, validated)
    if not changes:
        print('✓ Vercel web environment already matches SSM (no writes)')
        return

    attempted = [entry['key'] for entry in changes]
    try:
        client.upsert_env_vars(changes)
    except Exception as exc:
        compensation_failures = _compensate(client, snapshot, attempted)
        suffix = (
            f'; compensation failed for: {", ".join(compensation_failures)}'
            if compensation_failures
            else '; preflight snapshot restored'
        )
        message = f'{exc}{suffix}; redeploy blocked.'
        alert(message)
        raise
    print(f'✓ Synced {len(changes)} Vercel production Config variable(s); values never printed')


class VercelHttpClient:
    """Minimal Vercel REST client with bounded retries on transient errors."""

    def __init__(  # noqa: PLR0913, PLR0917 - injectable HTTP seams
        self,
        token: str,
        project_id: str,
        team_id: str | None = None,
        max_attempts: int = 5,
        sleep: Callable[[float], None] = time.sleep,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = token
        self._project_id = project_id
        self._team_id = team_id
        self._max_attempts = max_attempts
        self._sleep = sleep
        self._client = httpx.Client(
            base_url=VERCEL_API_URL,
            timeout=httpx.Timeout(30.0),
            headers={'Authorization': f'Bearer {token}'},
            transport=transport,
        )

    def __enter__(self) -> VercelHttpClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        self._client.close()

    def _query(self) -> dict[str, str]:
        return {'teamId': self._team_id} if self._team_id else {}

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        last_error: Exception | None = None
        params = dict(self._query())
        extra_params = kwargs.pop('params', None)
        if isinstance(extra_params, Mapping):
            params.update(extra_params)
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = self._client.request(method, path, params=params, **kwargs)
            except httpx.HTTPError as exc:
                last_error = exc
            else:
                if response.status_code < HTTP_ERROR_THRESHOLD:
                    if response.status_code == NO_CONTENT_STATUS or not response.content:
                        return None
                    return response.json()
                if response.status_code not in {409, 429, 500, 502, 503, 504}:
                    raise SyncError(
                        f'Vercel API {method} {path} failed with status {response.status_code}'
                    )
                last_error = SyncError(
                    f'Vercel API {method} {path} transient status {response.status_code}'
                )
            if attempt < self._max_attempts:
                self._sleep(min(2**attempt * 0.25, 4.0))
        raise SyncError(f'Vercel API {method} {path} retries exhausted: {last_error}')

    def list_env_vars(self) -> list[dict[str, Any]]:
        payload = self._request(
            'GET',
            f'/v10/projects/{self._project_id}/env',
            params=dict(self._query(), decrypt='true'),
        )
        envs = payload.get('envs', []) if isinstance(payload, dict) else payload
        return [dict(item) for item in envs if isinstance(item, dict)]

    def upsert_env_vars(self, entries: list[dict[str, Any]]) -> None:
        payload = self._request(
            'POST',
            f'/v10/projects/{self._project_id}/env',
            params=dict(self._query(), upsert='true'),
            json=entries,
        )
        failed: list[str] = []
        if isinstance(payload, dict):
            for item in payload.get('failed') or []:
                if isinstance(item, dict):
                    failed.append(str(item.get('key') or item.get('error') or 'unknown'))
        elif isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict) and (item.get('error') or item.get('failed')):
                    failed.append(str(item.get('key') or 'unknown'))
        if failed:
            raise PartialSyncError(failed)

    def delete_env_var(self, env_id: str) -> None:
        self._request('DELETE', f'/v9/projects/{self._project_id}/env/{env_id}')


def default_alert(message: str) -> None:
    """Surface the failure to the workflow and its operators."""
    print(f'::error::{message}', file=sys.stderr)
    print(message, file=sys.stderr)


def _client_from_args(args: argparse.Namespace, sleep: Callable[[float], None]) -> VercelHttpClient:
    if not args.token:
        raise SyncError('VERCEL_TOKEN is required')
    if not args.project:
        raise SyncError('VERCEL_PROJECT_ID (or --project) is required')
    return VercelHttpClient(
        token=args.token,
        project_id=args.project,
        team_id=args.team_id,
        sleep=sleep,
    )


def check_preview_scope(client: VercelEnvAPI) -> None:
    env_vars = client.list_env_vars()
    violations = preview_scope_violations(env_vars, production_values(env_vars))
    if violations:
        raise SyncError(
            'Preview scope leaks production configuration for: ' + ', '.join(violations)
        )
    print('✓ Preview scope clean: no allow-listed production value is preview-scoped')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', default='prod', help='SSM environment prefix (prod)')
    parser.add_argument('--region', default=None, help='AWS region for SSM reads')
    parser.add_argument('--token', default=None, help='Vercel token (VERCEL_TOKEN)')
    parser.add_argument('--project', default=None, help='Vercel project id (VERCEL_PROJECT_ID)')
    parser.add_argument('--team-id', default=None, help='Vercel team id (VERCEL_TEAM_ID)')
    parser.add_argument(
        '--check-preview-scope',
        action='store_true',
        help='Only assert preview scope; never prints values',
    )
    parser.add_argument(
        '--dry-run', action='store_true', help='Validate SSM and report, but do not write'
    )
    args = parser.parse_args(argv)

    args.token = args.token or os.getenv('VERCEL_TOKEN')
    args.project = args.project or os.getenv('VERCEL_PROJECT_ID')
    args.team_id = args.team_id or os.getenv('VERCEL_TEAM_ID')
    region = args.region or os.getenv('AWS_REGION', 'us-east-1')

    alerted: list[str] = []

    try:
        with _client_from_args(args, sleep=time.sleep) as client:
            if args.check_preview_scope:
                check_preview_scope(client)
                return 0

            desired = load_web_env_from_ssm(
                fetch_parameters=lambda path: fetch_ssm_parameters(path, region),
                env=args.environment,
            )
            if args.dry_run:
                print(f'✓ SSM web path validated ({len(desired)} keys); dry run, no writes')
                return 0

            def alert(message: str, reported: list[str] = alerted) -> None:
                default_alert(message)
                reported.append(message)

            sync_vercel_env(desired=desired, client=client, alert=alert)
    except SyncError as exc:
        # A failed sync already alerted with its compensation result; do not
        # emit a second annotation. Validation failures alert here.
        if not alerted:
            default_alert(str(exc))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
