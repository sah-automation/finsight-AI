"""FinSight Platform CLI - Main entry point.

Local tooling for platform_admin operations:
- Company onboarding and management
- Platform-wide settings and monitoring
- Quota and usage management
"""

from __future__ import annotations

import sys

import typer
from rich.console import Console

from finsight.platform.commands.backfill_identity_links import app as backfill_identity_links_app
from finsight.platform.commands.create_company import app as create_company_app
from finsight.platform.commands.list_companies import app as list_companies_app

app = typer.Typer(
    name='finsight-platform',
    help='FinSight Platform CLI - Local tooling for platform_admin operations',
    no_args_is_help=True,
    add_completion=False,
)

console = Console()


# Add subcommands
app.add_typer(list_companies_app, name='list-companies')
app.add_typer(create_company_app, name='create-company')
app.add_typer(backfill_identity_links_app, name='backfill-identity-links')


# Placeholder commands for future features
@app.command(name='update-company-status')
def update_company_status(
    company_id: str = typer.Argument(..., help='Company ID'),
    status: str = typer.Argument(..., help='New status: active, suspended, deleted'),
    config_file: str | None = typer.Option(None, '--config', '-c', help='Path to .env config file'),
    platform_admin_email: str = typer.Option(
        ..., '--platform-admin-email', '-p', help='Platform admin email (for audit log)'
    ),
) -> None:
    """Update a company's status."""
    console.print(
        f'[yellow]Not yet implemented:[/yellow] update-company-status {company_id} {status}'
    )
    console.print('[dim]This will be implemented in a future iteration.[/dim]')
    raise typer.Exit(1)


@app.command(name='set-quota')
def set_quota(
    company_id: str = typer.Argument(..., help='Company ID'),
    quota_type: str = typer.Argument(..., help='Quota type: documents, storage, users, api_calls'),
    limit: int = typer.Argument(..., help='New quota limit'),
    config_file: str | None = typer.Option(None, '--config', '-c', help='Path to .env config file'),
    platform_admin_email: str = typer.Option(
        ..., '--platform-admin-email', '-p', help='Platform admin email (for audit log)'
    ),
) -> None:
    """Set a quota for a company."""
    console.print(
        f'[yellow]Not yet implemented:[/yellow] set-quota {company_id} {quota_type} {limit}'
    )
    console.print('[dim]This will be implemented in a future iteration.[/dim]')
    raise typer.Exit(1)


@app.command(name='show-usage')
def show_usage(
    company_id: str = typer.Argument(..., help='Company ID'),
    config_file: str | None = typer.Option(None, '--config', '-c', help='Path to .env config file'),
) -> None:
    """Show usage and cost for a company."""
    console.print(f'[yellow]Not yet implemented:[/yellow] show-usage {company_id}')
    console.print('[dim]This will be implemented in a future iteration.[/dim]')
    raise typer.Exit(1)


@app.command(name='health')
def platform_health(
    config_file: str | None = typer.Option(None, '--config', '-c', help='Path to .env config file'),
) -> None:
    """Show platform health and metrics."""
    console.print('[yellow]Not yet implemented:[/yellow] health')
    console.print('[dim]This will be implemented in a future iteration.[/dim]')
    raise typer.Exit(1)


def main() -> None:
    """Main entry point for the platform CLI."""
    try:
        app()
    except KeyboardInterrupt:
        console.print('\n[yellow]Interrupted[/yellow]')
        sys.exit(130)
    except Exception as e:
        console.print(f'[red]Error:[/red] {e}')
        sys.exit(1)


if __name__ == '__main__':
    main()
