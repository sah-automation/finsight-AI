"""Create company command for the platform CLI."""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

import typer
from rich.console import Console
from rich.panel import Panel

from finsight.adapters.audit.postgres_audit_log import PostgresAuditLog
from finsight.application.onboarding.models import CreateCompanyInput
from finsight.composition import create_onboarding_use_case
from finsight.platform.platform_audit_log import build_platform_audit_log
from finsight.platform.platform_cli_settings import load_platform_config
from finsight.platform.platform_database import PlatformDatabase

if TYPE_CHECKING:
    from finsight.core.config.models import Config

app = typer.Typer(name='create-company', help='Create a new company (onboard a tenant)')
console = Console()


def _build_invitation_url(
    config: Config, invitation_code: str | None
) -> tuple[str | None, str | None, str | None, str | None]:
    invitation_url = None
    cognito_domain = getattr(config.auth, 'cognito_domain', '')
    client_id = getattr(config.auth, 'cognito_client_id', '')
    app_url = getattr(config.auth, 'app_url', '')
    if invitation_code and cognito_domain and client_id and app_url:
        if not cognito_domain.startswith('http'):
            cognito_domain = f'https://{cognito_domain}'
        invitation_url = (
            f'{cognito_domain}/signup?client_id={client_id}'
            f'&redirect_uri={app_url}/callback&invitation_code={invitation_code}'
        )
    return invitation_url, cognito_domain, client_id, app_url


def _format_result(result: Any, admin_email: str, invitation_url: str | None) -> dict[str, Any]:
    return {
        'company_id': str(result.company_id),
        'status': result.status.value,
        'company_name': result.company.name if result.company else '',
        'slug': result.company.slug if result.company else '',
        'region': result.region,
        'admin_email': admin_email,
        'request_key': result.request_key,
        'partition_names': result.partition_names,
        'cells': result.cells,
        'invitation_code': getattr(result, 'invitation_code', None),
        'invitation_expires_at': getattr(result, 'invitation_expires_at', None),
        'invitation_url': invitation_url,
    }


async def _run_create(
    config: Config,
    company_name: str,
    region: str,
    admin_email: str,
    platform_admin_email: str,
    request_key: str | None,
) -> dict[str, Any]:
    async with PlatformDatabase(config) as db, db.session() as session:
        base_audit_log = PostgresAuditLog(session=session, config=config)
        platform_audit_log = build_platform_audit_log(base_audit_log, platform_admin_email)
        use_case = create_onboarding_use_case(
            config=config, session=session, audit_log=platform_audit_log
        )
        result = await use_case(
            CreateCompanyInput(
                company_name=company_name,
                region=region,
                admin_email=admin_email,
                request_key=request_key,
            )
        )
        invitation_url, _, _, _ = _build_invitation_url(
            config, getattr(result, 'invitation_code', None)
        )
        return _format_result(result, admin_email, invitation_url)


def _display_result(result: dict[str, Any]) -> None:
    """Display the create company result."""
    status_color = 'green' if result['status'] == 'ready' else 'red'
    console.print(
        Panel.fit(
            f'[bold]Company Created Successfully[/bold]\n\n'
            f'Company ID: [cyan]{result["company_id"]}[/cyan]\n'
            f'Name: [green]{result["company_name"]}[/green]\n'
            f'Slug: [blue]{result["slug"]}[/blue]\n'
            f'Region: [magenta]{result["region"]}[/magenta]\n'
            f'Admin Email: [yellow]{result["admin_email"]}[/yellow]\n'
            f'Status: [{status_color}]{result["status"].upper()}[/{status_color}]\n'
            f'Partitions: [dim]{", ".join(result["partition_names"]) or "none"}[/dim]\n'
            f'Cells: {result["cells"]}',
            title='Onboarding Result',
            border_style='green',
        )
    )

    if result.get('request_key'):
        console.print(f'\n[dim]Request Key: {result["request_key"]}[/dim]')

    # Display invitation URL if available
    invitation_url = result.get('invitation_url')
    invitation_code = result.get('invitation_code')
    invitation_expires_at = result.get('invitation_expires_at')
    if invitation_url:
        console.print(
            Panel.fit(
                f'[bold]Secure Invitation Link[/bold]\n\n'
                f'[green]{invitation_url}[/green]\n\n'
                f'[dim]Invitation Code: {invitation_code}[/dim]\n'
                f'[dim]Expires: {invitation_expires_at}[/dim]\n\n'
                f'[yellow]Share this link securely with the company admin.[/yellow]\n'
                f'[yellow]The code is single-use and expires in 7 days.[/yellow]',
                title='Invitation',
                border_style='blue',
            )
        )
    elif invitation_code:
        msg = (
            '[bold]Invitation Code Generated[/bold]\n\n'
            f'Code: [cyan]{invitation_code}[/cyan]\n'
            f'Expires: [dim]{invitation_expires_at}[/dim]\n\n'
            '[yellow]Configure COGNITO_DOMAIN, COGNITO_CLIENT_ID, '
            'and APP_URL in .env[/yellow]\n'
            '[yellow]to generate the full sign-up URL.[/yellow]'
        )
        console.print(
            Panel.fit(
                msg,
                title='Invitation',
                border_style='yellow',
            )
        )


def _validate_inputs(region: str, admin_email: str, platform_admin_email: str) -> None:
    allowed_regions = {'us', 'us-east-1', 'us-west-2', 'us-east-2'}
    if region not in allowed_regions:
        allowed = ', '.join(sorted(allowed_regions))
        console.print(f"[red]Error:[/red] Region '{region}' is not approved. Allowed: {allowed}")
        raise typer.Exit(1)
    email_re = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    for label, value in (
        ('admin email', admin_email),
        ('platform admin email', platform_admin_email),
    ):
        if not email_re.match(value):
            console.print(f'[red]Error:[/red] Invalid {label}: {value}')
            raise typer.Exit(1)


@app.callback(invoke_without_command=True)
def create_company(
    ctx: typer.Context,
    name: str = typer.Option(..., '--name', '-n', help='Company name'),
    region: str = typer.Option(..., '--region', '-r', help='Company region (e.g., us-east-1)'),
    admin_email: str = typer.Option(..., '--admin-email', '-e', help='First admin user email'),
    platform_admin_email: str = typer.Option(
        ..., '--platform-admin-email', '-p', help='Platform admin email (for audit log actor_id)'
    ),
    request_key: str | None = typer.Option(None, '--request-key', '-k', help='Idempotency key'),
    config_file: str | None = typer.Option(None, '--config', '-c', help='Path to .env config file'),
) -> None:
    """Create a new company using the existing CreateCompany use case."""
    del ctx
    config = load_platform_config(config_file)
    _validate_inputs(region, admin_email, platform_admin_email)
    try:
        result = asyncio.run(
            _run_create(config, name, region, admin_email, platform_admin_email, request_key)
        )
        _display_result(result)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[red]Error creating company:[/red] {e}')
        raise typer.Exit(1) from e
