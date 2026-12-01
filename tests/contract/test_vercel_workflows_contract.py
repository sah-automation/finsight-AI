"""Contract: the Vercel workflows implement ADR-0015's deploy and preview policy.

The production path must be sync-then-hook, the daily resync must be the same
idempotent write path, previews must build the mock BFF and run smoke/a11y
checks, and the preview-scope guard must never print configuration values.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / '.github' / 'workflows'


def _workflow(name: str) -> dict[str, Any]:
    document = yaml.safe_load((WORKFLOWS / name).read_text(encoding='utf-8'))
    assert isinstance(document, dict), f'{name} must be a mapping'
    return document


def _triggers(document: dict[str, Any]) -> dict[str, Any]:
    triggers = document.get('on')
    assert isinstance(triggers, dict), 'workflow must declare an on mapping'
    return triggers


def _job(document: dict[str, Any], name: str) -> dict[str, Any]:
    jobs = document.get('jobs')
    assert isinstance(jobs, dict), 'workflow must declare jobs'
    job = jobs.get(name)
    assert isinstance(job, dict), f'workflow must declare the {name} job'
    return job


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    steps = job.get('steps')
    assert isinstance(steps, list), 'job must declare steps'
    return [step for step in steps if isinstance(step, dict)]


def _step(job: dict[str, Any], name: str) -> dict[str, Any]:
    for step in _steps(job):
        if step.get('name') == name:
            return step
    raise AssertionError(f'missing workflow step: {name}')


def _step_names(job: dict[str, Any]) -> list[str]:
    return [str(step.get('name', '')) for step in _steps(job)]


def _run_text(job: dict[str, Any]) -> str:
    return '\n'.join(str(step.get('run', '')) for step in _steps(job))


class TestProductionSyncThenHook:
    def test_main_merge_runs_oidc_sync_before_the_deploy_hook(self) -> None:
        workflow = _workflow('vercel-production.yml')
        triggers = _triggers(workflow)
        assert triggers['push']['branches'] == ['main']
        assert workflow['permissions'] == {'id-token': 'write', 'contents': 'read'}

        job = _job(workflow, 'sync-and-deploy')
        names = _step_names(job)
        sync_index = names.index('Sync Vercel production environment from SSM')
        scope_index = names.index('Assert preview scope has no production value')
        hook_index = names.index('Trigger Vercel production deploy hook')
        assert sync_index < scope_index < hook_index

        sync_run = str(_step(job, 'Sync Vercel production environment from SSM')['run'])
        assert 'scripts/sync_vercel_env.py --environment prod' in sync_run
        assert '--dry-run' not in sync_run

        hook = _step(job, 'Trigger Vercel production deploy hook')
        assert hook['env']['VERCEL_DEPLOY_HOOK_URL'] == ('${{ secrets.VERCEL_DEPLOY_HOOK_URL }}')
        hook_run = str(hook['run'])
        assert '-X POST' in hook_run
        assert 'VERCEL_DEPLOY_HOOK_URL' in hook_run
        assert 'http_code' in hook_run
        assert 'echo "$VERCEL_DEPLOY_HOOK_URL"' not in hook_run
        assert 'cat "$VERCEL_DEPLOY_HOOK_URL"' not in hook_run

    def test_failed_sync_blocks_the_hook_because_steps_are_sequential(self) -> None:
        workflow = _workflow('vercel-production.yml')
        job = _job(workflow, 'sync-and-deploy')
        hook = _step(job, 'Trigger Vercel production deploy hook')
        assert 'if' not in hook
        assert 'continue-on-error' not in hook


class TestDailyResync:
    def test_daily_schedule_uses_the_same_idempotent_write_path(self) -> None:
        workflow = _workflow('vercel-resync.yml')
        assert _triggers(workflow)['schedule'] == [{'cron': '17 6 * * *'}]

        job = _job(workflow, 'resync')
        run_text = _run_text(job)
        assert 'scripts/sync_vercel_env.py --environment prod' in run_text
        assert '--check-preview-scope' in run_text
        assert 'create-secret' not in run_text
        assert 'secretsmanager' not in run_text
        assert 'rotate' not in run_text.lower()
        assert 'VERCEL_DEPLOY_HOOK_URL' not in run_text


class TestPreviewGuard:
    def test_pull_request_check_reads_scope_without_values(self) -> None:
        workflow = _workflow('vercel-preview-guard.yml')
        assert 'pull_request' in _triggers(workflow)

        job = _job(workflow, 'preview-scope')
        condition = str(job['if'])
        assert 'github.event.pull_request.head.repo.full_name == github.repository' in condition

        scope_step = _step(job, 'Assert preview scope has no production value')
        assert '--check-preview-scope' in str(scope_step['run'])
        run_text = _run_text(job)
        assert 'echo "$VERCEL_TOKEN"' not in run_text
        assert 'echo "$VERCEL_PROJECT_ID"' not in run_text
        assert 'echo "$VERCEL_TEAM_ID"' not in run_text


class TestWebPreviewJob:
    def test_preview_builds_the_mock_target_and_runs_smoke_then_a11y(self) -> None:
        workflow = _workflow('web.yml')
        job = _job(workflow, 'preview')

        build = _step(job, 'Build the preview with the mock BFF')
        assert build['env']['PREVIEW_API_TARGET'] == 'mock'
        assert build['env']['VERCEL_ENV'] == 'preview'
        assert build['env']['NODE_ENV'] == 'production'

        smoke = str(_step(job, 'Smoke-test the built preview mock endpoints')['run'])
        for endpoint in ('health', 'current-user', 'kpis'):
            assert f'/api/backend/{endpoint}' in smoke
        assert 'values not printed' in smoke

        a11y = _step(job, 'Accessibility checks')
        assert a11y['run'] == 'npm run test:a11y'

    def test_production_web_build_never_selects_the_mock_target(self) -> None:
        workflow = _workflow('web.yml')
        build = _step(_job(workflow, 'web'), 'Build')
        assert 'PREVIEW_API_TARGET' not in build['env']
        assert build['env']['NODE_ENV'] == 'production'


class TestVercelProjectConfig:
    def test_main_auto_deploy_is_disabled_for_sync_then_hook(self) -> None:
        document = yaml.safe_load((REPO_ROOT / 'web' / 'vercel.json').read_text(encoding='utf-8'))
        assert document['git']['deploymentEnabled']['main'] is False
