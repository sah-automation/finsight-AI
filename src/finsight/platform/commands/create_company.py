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
from finsight.platform.audit import build_platform_audit_log
from finsight.platform.config import load_platform_config
from finsight.platform.database import PlatformDatabase

if TYPE_CHECKING:
    from finsight.core.config.models import Config

app = typer.Typer(name='create-company', help='Create a new company (onboard a tenant)')
console = Console()


async def _create_company(  # noqa: PLR0913, PLR0917
    config: Config,
    company_name: str,
    region: str,
    admin_email: str,
    platform_admin_email: str,
    request_key: str | None = None,
) -> dict[str, Any]:
    """Create a company using the existing CreateCompany use case.

    This uses the composition root to wire dependencies and the existing
    CreateCompany use case without modification.
    """
    # Build the onboarding use case via composition root
    # We need to provide a platform audit log wrapper
    async with PlatformDatabase(config) as db, db.session() as session:
        # Build the use case with platform audit log
        # We need to create a custom audit log that adds platform actor

        # Build the base audit log adapter
        base_audit_log = PostgresAuditLog(session=session, config=config)

        # Wrap it with platform actor context
        platform_audit_log = build_platform_audit_log(base_audit_log, platform_admin_email)

        # Build the use case with our platform audit log
        use_case = create_onboarding_use_case(
            config=config,
            session=session,
            audit_log=platform_audit_log,
        )

        # Prepare input
        input_data = CreateCompanyInput(
            company_name=company_name,
            region=region,
            admin_email=admin_email,
            request_key=request_key,
        )

        # Execute
        result = await use_case(input_data)

        # Build invitation URL if we have the code and config values
        invitation_code = getattr(result, 'invitation_code', None)
        invitation_expires_at = getattr(result, 'invitation_expires_at', None)
        invitation_url = None
        if invitation_code:
            cognito_domain = getattr(config, 'cognito_domain', None) or getattr(
                config, 'COGNITO_DOMAIN', None
            )
            client_id = getattr(config, 'cognito_client_id', None) or getattr(
                config, 'COGNITO_CLIENT_ID', None
            )
            app_url = getattr(config, 'app_url', None) or getattr(config, 'APP_URL', None)
            if cognito_domain and client_id and app_url:
                # Ensure cognito_domain has https:// prefix
                if not cognito_domain.startswith('http'):
                    cognito_domain = f'https://{cognito_domain}'
                invitation_url = (
                    f'{cognito_domain}/signup?client_id={client_id}'
                    f'&redirect_uri={app_url}/callback&invitation_code={invitation_code}'
                )

            # Format result
            return {
                'company_id': str(result.company_id),
                'status': result.status.value,
                'company_name': result.company.name if result.company else company_name,
                'slug': result.company.slug if result.company else '',
                'region': result.region,
                'admin_email': admin_email,
                'request_key': result.request_key,
                'partition_names': result.partition_names,
                'cells': result.cells,
                'invitation_code': invitation_code,
                'invitation_expires_at': invitation_expires_at,
                'invitation_url': invitation_url,
            }

    # Explicit return for type checker (never reached)
    raise RuntimeError('Unexpected code path in _create_company')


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


@app.callback(invoke_without_command=True)
def create_company(  # noqa: PLR0913, PLR0917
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
    """Create a new company (onboard a tenant).

    This uses the existing CreateCompany use case through the composition root,
    ensuring consistency with the main application.
    """
    # Load config
    config = load_platform_config(config_file)

    # Validate region
    allowed_regions = {'us', 'us-east-1', 'us-west-2', 'us-east-2'}
    if region not in allowed_regions:
        allowed = ', '.join(allowed_regions)
        console.print(f"[red]Error:[/red] Region '{region}' is not approved. Allowed: {allowed}")
        raise typer.Exit(1)

    # Validate email
    email_re = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    if not email_re.match(admin_email):
        console.print(f'[red]Error:[/red] Invalid admin email: {admin_email}')
        raise typer.Exit(1)
    if not email_re.match(platform_admin_email):
        console.print(f'[red]Error:[/red] Invalid platform admin email: {platform_admin_email}')
        raise typer.Exit(1)

    # Run async function
    try:
        result = asyncio.run(
            _create_company(
                config=config,
                company_name=name,
                region=region,
                admin_email=admin_email,
                platform_admin_email=platform_admin_email,
                request_key=request_key,
            )
        )
        _display_result(result)
    except typer.Exit:
        raise
    except Exception as e:
        console.print(f'[red]Error creating company:[/red] {e}')
        raise typer.Exit(1) from e
