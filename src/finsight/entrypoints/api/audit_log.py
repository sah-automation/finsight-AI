"""API entrypoint for Audit Log listing (Phase 2.6)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from finsight.composition.container import get_container
from finsight.core.config import get_config, load_config
from finsight.core.config.loader import ConfigError
from finsight.domain.value_objects.audit_log_entry import (
    actor_display_fallback,
    detail_display_fallback,
    resource_display_fallback,
)

from ._shared import _await
from .action_permission import ActionPermission
from .api_principal import ApiPrincipal  # noqa: TC001
from .audit_log_actions_response import AuditLogActionsResponse
from .audit_log_entry_response import AuditLogEntryResponse
from .audit_log_page_response import AuditLogPageResponse
from .audit_log_paginator import AuditLogPaginator

router = APIRouter(prefix='/audit-logs', tags=['audit_log'])
audit_log_view_dependency = ActionPermission('view_audit_log')


class _AuditLogQueryParams(BaseModel):
    """Query parameters for audit log list endpoint."""

    action: list[str] | None = None
    actor_id: UUID | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    from_date: str | None = None
    to_date: str | None = None
    query: str | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    cursor: str | None = None

    model_config = ConfigDict(extra='forbid')


def _load_audit_log_paginator() -> AuditLogPaginator:
    """Build the paginator from validated config without a test-config fallback."""
    try:
        config = get_config()
    except ConfigError:
        try:
            config = load_config()
        except ConfigError as exc:
            raise HTTPException(
                status_code=500, detail='Service configuration is unavailable.'
            ) from exc

    audit_log_config = getattr(config, 'audit_log', None)
    if audit_log_config is None:
        raise HTTPException(status_code=500, detail='Service configuration is unavailable.')

    return AuditLogPaginator(
        default_page_size=getattr(audit_log_config, 'page_size_default', 50),
        max_page_size=getattr(audit_log_config, 'page_size_max', 100),
    )


def _get_container_repository(container: Any, name: str) -> Any:
    repository = getattr(container, name, None)
    if repository is None:
        raise HTTPException(status_code=500, detail='Audit log data is temporarily unavailable.')
    return repository


async def _convert_entries(entries: list[Any]) -> list[AuditLogEntryResponse]:
    """Convert domain AuditLogEntry objects to API response models."""
    result = []
    for entry in entries:
        result.append(
            AuditLogEntryResponse(
                id=str(entry.id),
                actor_id=str(entry.actor_id) if entry.actor_id else None,
                action=entry.action,
                resource_type=entry.resource_type,
                resource_id=entry.resource_id,
                detail=entry.detail,
                actor_display_name=getattr(entry, 'actor_display_name', None)
                or actor_display_fallback(getattr(entry, 'actor_id', None)),
                resource_display_text=getattr(entry, 'resource_display_text', None)
                or resource_display_fallback(getattr(entry, 'resource_type', None)),
                detail_display_text=getattr(entry, 'detail_display_text', None)
                or detail_display_fallback(),
                created_at=entry.created_at.isoformat()
                if hasattr(entry.created_at, 'isoformat')
                else str(entry.created_at),
            )
        )
    return result


@router.get('', operation_id='list_audit_logs')
async def list_audit_logs(
    principal: ApiPrincipal = Depends(audit_log_view_dependency),
    params: _AuditLogQueryParams = Query(),
) -> AuditLogPageResponse:
    """List audit log entries for the authenticated company."""
    paginator = _load_audit_log_paginator()
    # Resolve limit using config-derived defaults and bounds
    resolved_limit = paginator.resolve_limit(params.limit)
    container = get_container()
    audit_log_repository = _get_container_repository(container, 'audit_log_read')

    try:
        page = await _await(
            _fetch_audit_log_page(audit_log_repository, principal, params, resolved_limit)
        )
    except ValueError as exc:
        if 'Invalid cursor' in str(exc):
            raise HTTPException(status_code=400, detail='Invalid cursor.') from exc
        raise

    items = await _convert_entries(page.items)

    return AuditLogPageResponse(
        contract_version=1,
        items=items,
        next_cursor=page.next_cursor,
    )


@router.get('/actions', operation_id='list_audit_log_actions')
async def list_audit_log_actions(
    principal: ApiPrincipal = Depends(audit_log_view_dependency),
) -> AuditLogActionsResponse:
    """List distinct audit action values for the authenticated company."""
    container = get_container()
    audit_log_repository = _get_container_repository(container, 'audit_log_read')

    try:
        actions = await _await(audit_log_repository.list_actions(UUID(principal.company_id)))
    except RuntimeError as exc:
        raise HTTPException(
            status_code=500, detail='Audit log data is temporarily unavailable.'
        ) from exc

    return AuditLogActionsResponse(contract_version=1, actions=list(actions))


async def _fetch_audit_log_page(
    repo: Any, principal: ApiPrincipal, params: _AuditLogQueryParams, resolved_limit: int
) -> Any:
    """Fetch a page of audit log entries."""
    from_ts, to_ts = _parse_date_params(params.from_date, params.to_date)
    return await repo.list_entries(
        UUID(principal.company_id),
        action=params.action,
        actor_id=params.actor_id,
        resource_type=params.resource_type,
        resource_id=params.resource_id,
        from_ts=from_ts,
        to_ts=to_ts,
        query=params.query,
        limit=resolved_limit,
        cursor=params.cursor,
    )


def _parse_date_params(from_date: str | None, to_date: str | None) -> tuple[str | None, str | None]:
    """Convert date strings to ISO timestamps."""
    from_ts = f'{from_date}T00:00:00Z' if from_date else None
    to_ts = f'{to_date}T23:59:59Z' if to_date else None
    return from_ts, to_ts


__all__ = ['audit_log_view_dependency', 'router']


def _flatten_optional_query_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Flatten optional query parameter schemas for OpenAPI."""
    variants = schema.get('anyOf')
    if not isinstance(variants, list):
        return schema
    concrete = next((variant for variant in variants if variant.get('type') != 'null'), None)
    if concrete is None:
        return schema
    extras = {key: value for key, value in schema.items() if key != 'anyOf'}
    return {**concrete, **extras}


def _install_audit_log_openapi_schema(app: Any, config: Any) -> None:
    """Publish config-derived audit log page-size bounds in the OpenAPI schema."""
    base_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema: dict[str, Any] = base_openapi()
        audit_log_config = getattr(config, 'audit_log', None)
        if audit_log_config is not None:
            parameters = schema['paths']['/audit-logs']['get']['parameters']
            for parameter in parameters:
                parameter['schema'] = _flatten_optional_query_schema(parameter['schema'])
                if parameter.get('name') == 'limit':
                    parameter['schema']['default'] = getattr(
                        audit_log_config, 'page_size_default', 50
                    )
                    parameter['schema']['maximum'] = getattr(audit_log_config, 'page_size_max', 100)
        return schema

    app.openapi = openapi
