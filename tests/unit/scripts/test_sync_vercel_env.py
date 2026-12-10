"""Tests for the Vercel web environment sync script.

The script reads the allow-listed values from SSM, writes them as readable
encrypted Config variables in one batch, and compensates from a preflight
snapshot when anything fails. These tests pin the pure seams: validation,
snapshotting, change planning, compensation and the preview-scope assertion.
No test prints or asserts on a real secret value.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[3] / 'scripts' / 'sync_vercel_env.py'


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location('sync_vercel_env', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sync_vercel_env = _load_script()

VALID = {
    'BACKEND_API_URL': 'https://api.example.com',
    'COGNITO_REGION': 'us-east-1',
    'COGNITO_USER_POOL_ID': 'us-east-1_pool',
    'COGNITO_CLIENT_ID': 'client-id',
    'AWS_REGION': 'us-east-1',
    'SESSION_STORE': 'dynamodb',
    'SESSION_TABLE_NAME': 'finsight-prod-sessions',
    'SESSION_COOKIE_SECURE': 'true',
    'WEB_SESSION_ROLE_ARN': 'arn:aws:iam::069632763967:role/finsight-prod-web-runtime',
    'WEB_LOG_GROUP': '/aws/finsight/web-prod',
}


class FakeVercel:
    def __init__(self, env_vars: list[dict[str, Any]] | None = None) -> None:
        self.env_vars = env_vars or []
        self.upserts: list[list[dict[str, Any]]] = []
        self.deletes: list[str] = []
        self.fail_upsert = False
        self.fail_keys: list[str] = []
        self.fail_list_after: int | None = None
        self.list_calls = 0

    def list_env_vars(self) -> list[dict[str, Any]]:
        self.list_calls += 1
        if self.fail_list_after is not None and self.list_calls > self.fail_list_after:
            raise sync_vercel_env.SyncError('list failed')
        return [dict(item) for item in self.env_vars]

    def upsert_env_vars(self, entries: list[dict[str, Any]]) -> None:
        self.upserts.append([dict(entry) for entry in entries])
        if self.fail_upsert:
            raise sync_vercel_env.SyncError('upsert failed')
        if self.fail_keys:
            raise sync_vercel_env.PartialSyncError(self.fail_keys)
        for entry in entries:
            existing = next(
                (
                    item
                    for item in self.env_vars
                    if item['key'] == entry['key'] and 'production' in item['target']
                ),
                None,
            )
            if existing is None:
                self.env_vars.append(
                    {
                        'id': f'env-{entry["key"]}',
                        'key': entry['key'],
                        'value': entry['value'],
                        'target': ['production'],
                        'type': 'encrypted',
                    }
                )
            else:
                existing['value'] = entry['value']

    def delete_env_var(self, env_id: str) -> None:
        self.deletes.append(env_id)
        self.env_vars = [item for item in self.env_vars if item.get('id') != env_id]


def _prod_entry(key: str, value: str) -> dict[str, Any]:
    return {'id': f'env-{key}', 'key': key, 'value': value, 'target': ['production']}


class TestValidation:
    def test_allow_listed_values_pass(self) -> None:
        assert sync_vercel_env.validate_web_env(VALID) == VALID
        # The contract is closed on purpose; extend it deliberately.
        assert tuple(VALID) == sync_vercel_env.WEB_ENV_KEYS

    def test_missing_or_empty_key_fails_loudly(self) -> None:
        missing = dict(VALID)
        missing.pop('COGNITO_CLIENT_ID')
        with pytest.raises(sync_vercel_env.SyncError, match='COGNITO_CLIENT_ID'):
            sync_vercel_env.validate_web_env(missing)

        empty = dict(VALID, AWS_REGION='   ')
        with pytest.raises(sync_vercel_env.SyncError, match='AWS_REGION'):
            sync_vercel_env.validate_web_env(empty)

    def test_unexpected_key_fails_loudly(self) -> None:
        with pytest.raises(sync_vercel_env.SyncError, match='DATABASE_URL'):
            sync_vercel_env.validate_web_env(
                dict(VALID, DATABASE_URL='postgres://leak')
            )  # pragma: allowlist secret

    def test_invalid_typed_values_fail_loudly(self) -> None:
        for key, value in (
            ('BACKEND_API_URL', 'http://insecure.example.com'),
            ('SESSION_STORE', 'redis'),
            ('SESSION_COOKIE_SECURE', 'maybe'),
            ('WEB_SESSION_ROLE_ARN', 'finsight-prod-web-runtime'),
        ):
            with pytest.raises(sync_vercel_env.SyncError, match=key):
                sync_vercel_env.validate_web_env(dict(VALID, **{key: value}))

    def test_load_from_ssm_maps_suffixes_and_rejects_unknowns(self) -> None:
        parameters = {f'/finsight/prod/web/{key}': value for key, value in VALID.items()}
        loaded = sync_vercel_env.load_web_env_from_ssm(
            fetch_parameters=lambda _path: parameters, env='prod'
        )
        assert loaded == VALID

        parameters['/finsight/prod/web/MODEL_KEY'] = 'leak'
        with pytest.raises(sync_vercel_env.SyncError, match='MODEL_KEY'):
            sync_vercel_env.load_web_env_from_ssm(
                fetch_parameters=lambda _path: parameters, env='prod'
            )


class TestSnapshotAndPlan:
    def test_snapshot_reads_only_production_allow_listed_values(self) -> None:
        snapshot = sync_vercel_env.snapshot_production_env(
            [
                _prod_entry('BACKEND_API_URL', 'https://api.example.com'),
                {
                    'id': 'preview-1',
                    'key': 'COGNITO_REGION',
                    'value': 'us-west-2',
                    'target': ['preview'],
                },
                _prod_entry('UNRELATED', 'ignored'),
            ]
        )
        assert snapshot == {
            'BACKEND_API_URL': {'id': 'env-BACKEND_API_URL', 'value': 'https://api.example.com'}
        }

    def test_unreadable_prior_value_fails_before_writing(self) -> None:
        with pytest.raises(sync_vercel_env.SyncError, match='BACKEND_API_URL'):
            sync_vercel_env.snapshot_production_env(
                [{'id': 'env-1', 'key': 'BACKEND_API_URL', 'target': ['production']}]
            )

    def test_duplicate_production_entry_fails_loudly(self) -> None:
        with pytest.raises(sync_vercel_env.SyncError, match='BACKEND_API_URL'):
            sync_vercel_env.snapshot_production_env(
                [
                    _prod_entry('BACKEND_API_URL', 'https://one.example.com'),
                    _prod_entry('BACKEND_API_URL', 'https://two.example.com'),
                ]
            )

    def test_plan_skips_unchanged_values_and_updates_the_rest(self) -> None:
        desired = dict(VALID)
        snapshot = {key: {'id': f'env-{key}', 'value': value} for key, value in desired.items()}
        assert sync_vercel_env.plan_changes(snapshot, desired) == []

        changed = dict(desired, AWS_REGION='eu-west-1')
        changes = sync_vercel_env.plan_changes(snapshot, changed)
        assert [entry['key'] for entry in changes] == ['AWS_REGION']
        assert changes[0] == {
            'key': 'AWS_REGION',
            'value': 'eu-west-1',
            'type': 'encrypted',
            'target': ['production'],
        }


class TestSync:
    def test_idempotent_resync_writes_nothing(self) -> None:
        client = FakeVercel([_prod_entry(key, value) for key, value in VALID.items()])
        alerts: list[str] = []

        sync_vercel_env.sync_vercel_env(desired=VALID, client=client, alert=alerts.append)

        assert client.upserts == []
        assert alerts == []

    def test_batch_upsert_uses_encrypted_production_config_vars(self) -> None:
        client = FakeVercel([])
        sync_vercel_env.sync_vercel_env(desired=VALID, client=client, alert=lambda _: None)

        assert len(client.upserts) == 1
        batch = client.upserts[0]
        assert {entry['key'] for entry in batch} == set(VALID)
        assert all(entry['type'] == 'encrypted' for entry in batch)
        assert all(entry['target'] == ['production'] for entry in batch)

    def test_failure_restores_prior_values_and_deletes_new_keys(self) -> None:
        prior = dict(VALID)
        prior['AWS_REGION'] = 'us-west-2'
        client = FakeVercel(
            [_prod_entry(key, value) for key, value in prior.items() if key != 'SESSION_STORE']
        )
        client.fail_upsert = True
        alerts: list[str] = []

        with pytest.raises(sync_vercel_env.SyncError):
            sync_vercel_env.sync_vercel_env(desired=VALID, client=client, alert=alerts.append)

        # The preflight snapshot restored every previously-present key. A key
        # that did not exist before the failed sync must not be left behind.
        restored = {
            item['key']: item['value'] for item in client.env_vars if 'production' in item['target']
        }
        assert restored['AWS_REGION'] == 'us-west-2'
        assert 'SESSION_STORE' not in restored
        assert alerts and 'redeploy blocked' in alerts[0]

    def test_partial_failure_also_compensates(self) -> None:
        client = FakeVercel([_prod_entry(key, value) for key, value in VALID.items()])
        client.fail_keys = ['AWS_REGION']
        alerts: list[str] = []

        with pytest.raises(sync_vercel_env.PartialSyncError):
            sync_vercel_env.sync_vercel_env(
                desired=dict(
                    VALID, AWS_REGION='eu-west-1', BACKEND_API_URL='https://new.example.com'
                ),
                client=client,
                alert=alerts.append,
            )

        restored = {
            item['key']: item['value'] for item in client.env_vars if 'production' in item['target']
        }
        assert restored['AWS_REGION'] == 'us-east-1'
        assert restored['BACKEND_API_URL'] == VALID['BACKEND_API_URL']

    def test_listing_failure_during_compensation_still_restores_snapshot(self) -> None:
        prior = dict(VALID)
        prior['AWS_REGION'] = 'us-west-2'
        client = FakeVercel(
            [_prod_entry(key, value) for key, value in prior.items() if key != 'SESSION_STORE']
        )
        client.fail_upsert = True
        # The preflight snapshot read succeeds; the post-failure listing breaks.
        client.fail_list_after = 1
        alerts: list[str] = []

        with pytest.raises(sync_vercel_env.SyncError):
            sync_vercel_env.sync_vercel_env(desired=VALID, client=client, alert=alerts.append)

        restored = {
            item['key']: item['value'] for item in client.env_vars if 'production' in item['target']
        }
        assert restored['AWS_REGION'] == 'us-west-2'
        # The key that did not exist before is reported rather than guessed.
        assert alerts and 'SESSION_STORE' in alerts[0]


class TestPreviewScope:
    def test_preview_value_equal_to_production_is_a_violation(self) -> None:
        violations = sync_vercel_env.preview_scope_violations(
            [
                _prod_entry('COGNITO_REGION', 'us-east-1'),
                {
                    'id': 'preview-1',
                    'key': 'COGNITO_REGION',
                    'value': 'us-east-1',
                    'target': ['preview'],
                },
            ],
            {'COGNITO_REGION': 'us-east-1'},
        )
        assert violations == ['COGNITO_REGION']

    def test_preview_value_different_from_production_is_allowed(self) -> None:
        assert (
            sync_vercel_env.preview_scope_violations(
                [
                    _prod_entry('COGNITO_REGION', 'us-east-1'),
                    {
                        'id': 'preview-1',
                        'key': 'COGNITO_REGION',
                        'value': 'us-west-2',
                        'target': ['preview'],
                    },
                ],
                {'COGNITO_REGION': 'us-east-1'},
            )
            == []
        )

    def test_backend_api_url_must_never_be_preview_scoped(self) -> None:
        violations = sync_vercel_env.preview_scope_violations(
            [
                {
                    'id': 'preview-1',
                    'key': 'BACKEND_API_URL',
                    'value': 'https://preview.example.com',
                    'target': ['preview'],
                },
            ],
            {},
        )
        assert violations == ['BACKEND_API_URL']

    def test_unreadable_preview_value_fails_loudly(self) -> None:
        violations = sync_vercel_env.preview_scope_violations(
            [
                {
                    'id': 'preview-1',
                    'key': 'COGNITO_REGION',
                    'target': ['preview'],
                },
            ],
            {'COGNITO_REGION': 'us-east-1'},
        )
        assert violations == ['COGNITO_REGION (unreadable preview value)']


class TestVercelHttpClient:
    def test_list_merges_team_and_decrypt_query_parameters(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            assert request.method == 'GET'
            assert request.url.params['teamId'] == 'team-1'
            assert request.url.params['decrypt'] == 'true'
            return httpx.Response(200, json={'envs': [{'id': 'env-1', 'key': 'AWS_REGION'}]})

        client = sync_vercel_env.VercelHttpClient(
            token='token',  # pragma: allowlist secret
            project_id='project-1',
            team_id='team-1',
            transport=httpx.MockTransport(handler),
        )
        with client:
            envs = client.list_env_vars()

        assert envs == [{'id': 'env-1', 'key': 'AWS_REGION'}]
        assert len(seen) == 1

    def test_upsert_reports_partial_failure_keys(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    'created': [{'key': 'AWS_REGION'}],
                    'failed': [{'key': 'COGNITO_REGION', 'error': 'concurrent update'}],
                },
            )

        client = sync_vercel_env.VercelHttpClient(
            token='token',  # pragma: allowlist secret
            project_id='project-1',
            transport=httpx.MockTransport(handler),
        )
        with client, pytest.raises(sync_vercel_env.PartialSyncError, match='COGNITO_REGION'):
            client.upsert_env_vars([{'key': 'AWS_REGION', 'value': 'us-east-1'}])

    def test_retries_transient_status_with_backoff(self) -> None:
        responses = iter([httpx.Response(429, json={}), httpx.Response(200, json={'envs': []})])
        sleeps: list[float] = []
        calls = 0

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return next(responses)

        client = sync_vercel_env.VercelHttpClient(
            token='token',  # pragma: allowlist secret
            project_id='project-1',
            transport=httpx.MockTransport(handler),
            sleep=sleeps.append,
        )
        with client:
            assert client.list_env_vars() == []

        assert calls == 2
        assert sleeps == [0.5]

    def test_non_retryable_status_fails_without_printing_the_body(self) -> None:
        client = sync_vercel_env.VercelHttpClient(
            token='token',  # pragma: allowlist secret
            project_id='project-1',
            transport=httpx.MockTransport(
                lambda _request: httpx.Response(403, json={'error': 'do-not-print-me'})
            ),
        )
        with client, pytest.raises(sync_vercel_env.SyncError) as caught:
            client.list_env_vars()

        assert '403' in str(caught.value)
        assert 'do-not-print-me' not in str(caught.value)

    def test_delete_accepts_no_content(self) -> None:
        client = sync_vercel_env.VercelHttpClient(
            token='token',  # pragma: allowlist secret
            project_id='project-1',
            transport=httpx.MockTransport(lambda _request: httpx.Response(204)),
        )
        with client:
            client.delete_env_var('env-1')


def test_main_without_a_token_reports_the_missing_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Failing before the client exists must still emit one actionable alert
    # instead of raising UnboundLocalError from the compensation guard.
    monkeypatch.delenv('VERCEL_TOKEN', raising=False)
    alerts: list[str] = []
    monkeypatch.setattr(sync_vercel_env, 'default_alert', alerts.append)

    assert sync_vercel_env.main(['--dry-run']) == 1
    assert alerts == ['VERCEL_TOKEN is required']
