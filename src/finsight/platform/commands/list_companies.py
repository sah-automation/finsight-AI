"""List companies command for the platform CLI."""

from __future__ import annotations

import asyncio
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from finsight.core.config.models import Config
from finsight.platform.database import PlatformDatabase

app = typer.Typer(name='list-companies', help='List all companies on the platform')
console = Console()


async def _list_companies(
    config: Config,
    limit: int = 100,
    offset: int = 0,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    """List companies from the database directly (bypassing RLS)."""
    async with PlatformDatabase(config) as db:
        # Build query with optional status filter
        where_clause = ''
        params: dict[str, Any] = {'limit': limit, 'offset': offset}

        if status_filter:
            where_clause = 'WHERE status = :status'
            params['status'] = status_filter

        query = f"""
            SELECT id, name, slug, status, region, created_at, updated_at
            FROM companies
            {where_clause}
            ORDER BY created_at DESC
            LIMIT :limit OFFSET :offset
        """

        rows = await db.fetchall(query, params)

        companies = []
        for row in rows:
            companies.append(
                {
                    'id': str(row[0]),
                    'name': row[1],
                    'slug': row[2],
                    'status': row[3],
                    'region': row[4],
                    'created_at': row[5],
                    'updated_at': row[6],
                }
            )
        return companies


def _display_companies(companies: list[dict[str, Any]], output_format: str = 'table') -> None:
    """Display companies in the requested format."""
    if output_format == 'json':
        import json

        console.print(json.dumps(companies, default=str, indent=2))
        return

    if output_format == 'csv':
        import csv
        import sys

        writer = csv.DictWriter(sys.stdout, fieldnames=companies[0].keys() if companies else [])
        writer.writeheader()
        writer.writerows(companies)
        return

    # Default: rich table
    if not companies:
        console.print('[yellow]No companies found.[/yellow]')
        return

    table = Table(title='Platform Companies')
    table.add_column('ID', style='cyan', no_wrap=True)
    table.add_column('Name', style='green')
    table.add_column('Slug', style='blue')
    table.add_column('Status', style='yellow')
    table.add_column('Region', style='magenta')
    table.add_column('Created At', style='dim')

    for company in companies:
        status_style = 'green' if company['status'] == 'active' else 'red'
        table.add_row(
            company['id'][:8] + '...',
            company['name'],
            company['slug'],
            f'[{status_style}]{company["status"]}[/{status_style}]',
            company['region'],
            str(company['created_at'])[:19] if company['created_at'] else 'N/A',
        )

    console.print(table)
    console.print(f'\n[dim]Total: {len(companies)} companies[/dim]')


@app.callback(invoke_without_command=True)
def list_companies(
    ctx: typer.Context,
    limit: int = typer.Option(100, '--limit', '-l', help='Maximum number of companies to return'),
    offset: int = typer.Option(0, '--offset', '-o', help='Number of companies to skip'),
    status: str | None = typer.Option(
        None, '--status', '-s', help='Filter by status (active/suspended/deleted)'
    ),
    output: str = typer.Option('table', '--output', '-f', help='Output format: table, json, csv'),
    config_file: str | None = typer.Option(None, '--config', '-c', help='Path to .env config file'),
) -> None:
    """List all companies on the platform."""
    # Load config
    from finsight.platform.config import load_platform_config

    config = load_platform_config(config_file)

    # Run async function
    companies = asyncio.run(
        _list_companies(config, limit=limit, offset=offset, status_filter=status)
    )

    # Display results
    _display_companies(companies, output_format=output)
