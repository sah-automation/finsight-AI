"""API entrypoint for notification preferences (Phase 2.6)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Body, Depends, HTTPException

from finsight.composition.container import get_container
from finsight.core.config import get_config, load_config
from finsight.core.config.loader import ConfigError
from finsight.core.types import CompanyId, UserId

from ._shared import _await
from .action_permission import AuthenticatedPrincipal
from .notifications_response import (
    NotificationPreferenceItem,
    NotificationPreferencesRequest,
    NotificationPreferencesResponse,
)

if TYPE_CHECKING:
    from .api_principal import ApiPrincipal

router = APIRouter(prefix='/notifications', tags=['notifications'])
# All authenticated roles can access notification preferences (no special permission action needed)
notifications_dependency = AuthenticatedPrincipal()


def _resolve_config() -> Any:
    """Load config, raising a 500 HTTPException when unavailable."""
    try:
        return get_config()
    except ConfigError:
        try:
            return load_config()
        except ConfigError as exc:
            raise HTTPException(
                status_code=500, detail='Service configuration is unavailable.'
            ) from exc


def _get_notification_prefs_repo() -> Any:
    """Get the notification preferences repository from the container."""
    container = get_container()
    repo = getattr(container, 'notification_preferences_repository', None)
    if repo is None:
        raise HTTPException(
            status_code=500, detail='Notification preferences repository not configured.'
        )
    return repo


def _get_event_types(config: Any) -> list[str]:
    """Get configured event types from config, raising 500 if not configured."""
    if config.notifications is None:
        raise HTTPException(status_code=500, detail='Notification event types not configured.')
    event_types = getattr(config.notifications, 'event_types', None)
    if not event_types:
        raise HTTPException(status_code=500, detail='Notification event types not configured.')
    return list(event_types)


def _build_preference_items(preferences: list[Any]) -> list[NotificationPreferenceItem]:
    """Convert domain preferences to API response items."""
    return [
        NotificationPreferenceItem(
            event_type=pref.event_type,
            email_enabled=pref.email_enabled,
            push_enabled=pref.push_enabled,
        )
        for pref in preferences
    ]


def _validate_event_type(event_type: str, event_types: list[str]) -> None:
    """Validate event_type is in configured event types."""
    if event_type not in event_types:
        raise HTTPException(
            status_code=422,
            detail=f'Unknown event_type: {event_type}. Configured: {event_types}',
        )


def _get_company_user_ids(principal: ApiPrincipal) -> tuple[CompanyId, UserId]:
    """Extract company_id and user_id from principal."""
    return CompanyId(principal.company_id), UserId(principal.user_id or '')


async def _fetch_all_preferences(
    repo: Any, company_id: CompanyId, user_id: UserId
) -> list[NotificationPreferenceItem]:
    """Fetch all preferences and convert to response items."""
    prefs = await _await(repo.get_preferences(company_id, user_id))
    return _build_preference_items(prefs)


@router.get('', operation_id='get_notification_preferences')
async def get_notification_preferences(
    principal: ApiPrincipal = Depends(notifications_dependency),
) -> NotificationPreferencesResponse:
    """Get the current user's notification preferences for all event types."""
    config = _resolve_config()
    notification_prefs_repo = _get_notification_prefs_repo()
    _get_event_types(config)  # Validate config

    company_id, user_id = _get_company_user_ids(principal)
    items = await _fetch_all_preferences(notification_prefs_repo, company_id, user_id)

    return NotificationPreferencesResponse(contract_version=1, items=items)


@router.put('', operation_id='update_notification_preference')
async def update_notification_preference(
    principal: ApiPrincipal = Depends(notifications_dependency),
    request: NotificationPreferencesRequest = Body(...),
) -> NotificationPreferencesResponse:
    """Update a single notification preference."""
    config = _resolve_config()
    notification_prefs_repo = _get_notification_prefs_repo()
    event_types = _get_event_types(config)

    _validate_event_type(request.event_type, event_types)

    company_id, user_id = _get_company_user_ids(principal)

    try:
        await _await(
            notification_prefs_repo.update_preference(
                company_id,
                user_id,
                request.event_type,
                email_enabled=request.email_enabled,
                push_enabled=request.push_enabled,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Return full list of preferences after update
    items = await _fetch_all_preferences(notification_prefs_repo, company_id, user_id)

    return NotificationPreferencesResponse(contract_version=1, items=items)


__all__ = [
    'NotificationPreferenceItem',
    'NotificationPreferencesRequest',
    'NotificationPreferencesResponse',
    'router',
]
