"""Tests for the operator identity-link backfill command."""

from __future__ import annotations

from typing import Any

from typer.testing import CliRunner

from finsight.application.onboarding.models import IdentityLinkRepairEntry
from finsight.core.types import CompanyId, UserId
from finsight.platform.commands import backfill_identity_links as command

COMPANY = CompanyId('company-a')
USER = UserId('user-1')


def _entry(outcome: str, *, error: str | None = None) -> IdentityLinkRepairEntry:
    return IdentityLinkRepairEntry(
        company_id=COMPANY,
        user_id=USER,
        current_identity_id=None,
        subject=None if outcome == 'failed' else 'sub-user',
        outcome=outcome,
        error=error,
    )


async def _fake_backfill(config: Any, **kwargs: Any) -> tuple[IdentityLinkRepairEntry, ...]:
    return (_entry('planned'),)


def test_command_defaults_to_a_dry_run(monkeypatch: Any) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_execute(config: Any, **kwargs: Any) -> tuple[IdentityLinkRepairEntry, ...]:
        calls.append(kwargs)
        return (_entry('planned'),)

    monkeypatch.setattr(command, 'load_platform_config', lambda _=None: object())
    monkeypatch.setattr(command, '_execute_backfill', fake_execute)

    result = CliRunner().invoke(command.app, ['--company', str(COMPANY)])

    assert result.exit_code == 0
    assert calls == [{'company_id': COMPANY, 'dry_run': True}]


def test_command_exits_non_zero_and_reports_the_affected_user_on_failure(
    monkeypatch: Any,
) -> None:
    async def fake_failure(config: Any, **kwargs: Any) -> tuple[IdentityLinkRepairEntry, ...]:
        return (_entry('failed', error='Cognito is unreachable'),)

    monkeypatch.setattr(command, 'load_platform_config', lambda _=None: object())
    monkeypatch.setattr(command, '_execute_backfill', fake_failure)

    result = CliRunner().invoke(command.app, ['--company', str(COMPANY), '--apply'])

    assert result.exit_code == 1
    assert str(USER) in result.output
    assert 'unreachable' in result.output
