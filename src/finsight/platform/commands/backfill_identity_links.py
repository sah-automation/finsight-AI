"""Backfill identity links command for the platform CLI."""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING

import typer
from rich.console import Console
from rich.table import Table

from finsight.adapters.audit.postgres_audit_log import PostgresAuditLog
from finsight.application.onboarding import BackfillIdentityLinks
from finsight.composition import create_onboarding_use_case
from finsight.composition.identity_directory import build_cognito_user_provisioning
from finsight.platform.platform_audit_log import build_platform_audit_log
from finsight.platform.platform_cli_settings import load_platform_config
from finsight.platform.platform_database import PlatformDatabase

if TYPE_CHECKING:
    from finsight.application.onboarding.models import IdentityLinkRepairEntry
    from finsight.core.config.models import Config

app = typer.Typer(
    name='backfill-identity-links', help='Repair user identity links from Cognito subjects'
)
console = Console()


def _display_entries(entries: list[IdentityLinkRepairEntry]) -> None:
    if not entries:
        console.print(
            '[yellow]No users found with a missing or email-shaped identity link.[/yellow]'
        )
        return

    table = Table(title='Identity Link Repair Plan')
    table.add_column('Company ID', style='cyan', no_wrap=True)
    table.add_column('User ID', style='green', no_wrap=True)
    table.add_column('Current Link', style='yellow')
    table.add_column('Subject', style='magenta')
    table.add_column('Outcome', style='bold')
    table.add_column('Error', style='red')

    for entry in entries:
        outcome = entry.outcome
        style = {
            'planned': 'blue',
            'applied': 'green',
            'unchanged': 'dim',
            'failed': 'red',
        }.get(outcome, 'white')
        table.add_row(
            str(entry.company_id)[:8] + '...',
            str(entry.user_id)[:8] + '...',
            entry.current_identity_id or '—',
            entry.subject or '—',
            f'[{style}]{outcome}[/{style}]',
            entry.error or '',
        )
    console.print(table)


async def _execute_backfill(
    config: Config,
    company_id: str | None = None,
    dry_run: bool = True,
) -> list[IdentityLinkRepairEntry]:
    """Execute the identity link backfill."""
    async with PlatformDatabase(config) as db, db.session() as session:
        base_audit_log = PostgresAuditLog(session=session, config=config)
        platform_audit_log = build_platform_audit_log(base_audit_log, 'platform-admin-cli')
        cognito_user_provisioning = build_cognito_user_provisioning(config=config)
        use_case = create_onboarding_use_case(
            config=config,
            session=session,
            audit_log=platform_audit_log,
            cognito_user_provisioning=cognito_user_provisioning,
        )
        backfill = BackfillIdentityLinks(
            user_repository=use_case._user_repository,
            cognito_user_provisioning=cognito_user_provisioning,
        )
        company_obj = None
        if company_id:
            from finsight.core.types import CompanyId

            company_obj = CompanyId(company_id)
        return list(await backfill.run(company_id=company_obj, dry_run=dry_run))


@app.callback(invoke_without_command=True)
def backfill_identity_links(
    ctx: typer.Context,
    company: str | None = typer.Option(None, '--company', '-c', help='Scope to one Company ID'),
    apply: bool = typer.Option(False, '--apply', help='Write changes (default: dry run)'),
    config_file: str | None = typer.Option(None, '--config', '-f', help='Path to .env config file'),
) -> None:
    """Repair user identity links by reading the Cognito subject for each user.

    The command scans users whose identity link is missing or still set to the
    email username (the pool uses email as the username, not the subject).
    """
    del ctx
    config = load_platform_config(config_file)
    try:
        entries = asyncio.run(_execute_backfill(config, company_id=company, dry_run=not apply))
        _display_entries(entries)
        if any(entry.outcome == 'failed' for entry in entries):
            sys.exit(1)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[red]Error:[/red] {e}')
        sys.exit(1)


if __name__ == '__main__':
    app()
