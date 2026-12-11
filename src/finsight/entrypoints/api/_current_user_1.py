# ruff: noqa: PLR0912, PLR0915, I001, F403, F405
from __future__ import annotations
from typing import Any
from fastapi import APIRouter, HTTPException, Request
from ._current_user_0 import *
from ._current_user_activation import _promote_invited_user
from ._current_user_profile import _profile_fields, _record_activity
from finsight.entrypoints.api.correlation_identity import extract_identity
import finsight.composition.container as container_mod


def _identity_context_from_request(request: Request) -> dict[str, str]:
    """Build the handler context from the identity the middleware verified.

    ``extract_identity`` already normalises blank and literal ``null`` /
    ``none`` values to ``None`` and lets verified state/claims win over
    client-supplied identity headers, so only present values are passed on.
    """
    company_id, user_id, role = extract_identity(request)
    return {
        key: str(value)
        for key, value in (('company_id', company_id), ('user_id', user_id), ('role', role))
        if value is not None
    }


async def _resolve_identity_bootstrap(identity_id: str | None) -> Any:
    """Resolve the caller's own linked user record for session bootstrap.

    Used only when verified identity exists but company/role claims are missing.
    Returns None when no trusted link exists or the repository is unavailable.
    """
    if not identity_id:
        return None
    try:
        container = container_mod.get_container()
    except Exception:  # noqa: BLE001 - defensive: any failure means no bootstrap
        return None
    repo = getattr(container, 'user_repository', None)
    if repo is None:
        return None
    resolve = getattr(repo, 'resolve_identity', None)
    if not callable(resolve):
        return None
    try:
        return await _await(resolve(identity_id))
    except Exception:  # noqa: BLE001 - defensive: any failure means no bootstrap
        return None


async def _resolve_company_name_from_container(company_id: str) -> str | None:
    """Resolve the company display name from the composition root.

    The current-user payload feeds the sidebar, which must show the company
    name. A request context does not carry it, so fall back to the company
    repository exactly as the Profile endpoint does. Any failure returns None
    and the caller keeps the documented id fallback.
    """
    try:
        container = container_mod.get_container()
    except Exception:  # noqa: BLE001 - defensive: any failure means no fallback
        return None
    candidates = []
    for name in ('company_repository', 'companies'):
        repo = getattr(container, name, None)
        if repo is not None and repo not in candidates:
            candidates.append(repo)
    if not candidates:
        return None
    try:
        return await _fetch_company_name(candidates, company_id)
    except Exception:  # noqa: BLE001 - defensive: any failure means no fallback
        return None


async def _handle(*args: Any, **kwargs: Any) -> Any:
    context, data = _extract_context_and_ids(*args, **kwargs)

    # User id (verified identity) is needed before bootstrap lookup.
    user_id_raw = _context_lookup(context, 'user_id', 'userId', 'uid', 'id', 'sub')
    if user_id_raw is None and isinstance(context, dict):
        user_id_raw = _get(context, 'user_id', 'userId', 'uid', 'id', 'sub')
    if user_id_raw is None:
        user_id_raw = data.get('user_id') or data.get('userId')
    user_id = str(user_id_raw) if user_id_raw is not None else None

    # Resolve company id only from authenticated context (never from body text).
    company_id_raw = _context_lookup(
        context, 'company_id', 'companyId', 'company', 'tenant_id', 'tenantId', 'tenant'
    )
    if company_id_raw is None and isinstance(context, dict):
        company_id_raw = _get(
            context, 'company_id', 'companyId', 'company', 'tenant_id', 'tenantId', 'tenant'
        )
    # Company id embedded on a company object.
    if company_id_raw is None and context is not None:
        company_obj = _context_lookup(context, 'company', 'account', 'tenant')
        if company_obj is not None and not isinstance(company_obj, (str, dict)):
            company_id_raw = _get(company_obj, 'id', 'company_id', 'companyId', 'tenant_id')

    role_raw = _context_lookup(
        context,
        'role',
        'user_role',
        'role_id',
        'roleId',
        'roles',
    )
    if role_raw is None and isinstance(context, dict):
        role_raw = _get(context, 'role', 'user_role', 'role_id', 'roleId', 'roles')
    role_id = _normalize_role(role_raw)

    linked_user = None
    # Resolve the caller's own linked row from trusted server-side records on
    # every current-user resolution. Verified token claims remain authoritative
    # for company and role, but the row is what records acceptance: an invited
    # row must become active on first resolution even when the token is fully
    # populated with claims (otherwise the Users pane shows Invited forever).
    if user_id is not None:
        linked_user = await _resolve_identity_bootstrap(user_id)
        if linked_user is not None:
            linked_user = await _promote_invited_user(linked_user)
            await _record_activity(linked_user)
            if company_id_raw is None:
                company_id_raw = _get(linked_user, 'company_id', 'companyId')
            if role_id is None:
                role_id = _normalize_role(_get(linked_user, 'role', 'role_id', 'roleId'))

    if company_id_raw is None:
        raise HTTPException(status_code=403, detail='Authenticated company context is required.')

    company_id = str(company_id_raw)
    if role_id is None:
        raise HTTPException(status_code=403, detail='Authenticated role context is required.')

    # Company display name (do not trust body-only supplied values cross-check).
    company_name = _context_lookup(
        context,
        'company_name',
        'company_display_name',
        'companyName',
        'displayName',
        'display_name',
    )
    if company_name is None and isinstance(context, dict):
        company_name = _get(
            context,
            'company_name',
            'company_display_name',
            'companyName',
            'displayName',
            'display_name',
        )
    if company_name is None:
        company_obj = _context_lookup(context, 'company', 'account', 'tenant')
        if isinstance(company_obj, dict) or company_obj is not None:
            company_name = _get(
                company_obj, 'name', 'company_name', 'display_name', 'company_display_name'
            )
    # Last resort: verify company name against company repository when available.
    if company_name is None:
        repo_candidates = _find_repo_candidates(args, kwargs, context)
        company_name = await _fetch_company_name(repo_candidates, company_id)
    if company_name is None:
        company_name = await _resolve_company_name_from_container(company_id)
    if company_name is None:
        # Fall back to company id only if no display name can be resolved.
        company_name = company_id

    # Permission matrix from config/permissions.yaml.
    config = _ensure_config()
    permissions_cfg = getattr(config, 'permissions', None)
    role_entries = (
        getattr(permissions_cfg, 'permissions', None) if permissions_cfg is not None else None
    )
    if not isinstance(role_entries, dict):
        if permissions_cfg is not None and hasattr(permissions_cfg, 'model_dump'):
            dumped = permissions_cfg.model_dump()
            role_entries = dumped.get('permissions')
        elif isinstance(permissions_cfg, dict):
            role_entries = permissions_cfg.get('permissions', permissions_cfg)
    if not isinstance(role_entries, dict) or role_id not in role_entries:
        raise HTTPException(status_code=403, detail='Unknown or unauthorized role.')

    entry = role_entries[role_id]
    if hasattr(entry, 'model_dump'):
        entry_dump = entry.model_dump()
    elif hasattr(entry, 'dict'):
        entry_dump = entry.dict()
    elif isinstance(entry, dict):
        entry_dump = entry
    else:
        entry_dump = {'categories': {}, 'role_actions': []}

    category_permissions: dict[str, list[str]] = {}
    categories = entry_dump.get('categories', {}) or {}
    if isinstance(categories, dict):
        for key, value in categories.items():
            if isinstance(value, (list, tuple, set)):
                category_permissions[str(key)] = [str(item) for item in value]
            else:
                category_permissions[str(key)] = [str(value)]

    role_actions: list[str] = [str(item) for item in (entry_dump.get('role_actions') or [])]

    permission_set: set[str] = set(role_actions)
    for actions in category_permissions.values():
        permission_set.update(str(item) for item in actions)

    permission_actions = sorted(permission_set)

    # Human readable role name from permissions config.
    role_name: str | None = None
    roles_list = getattr(permissions_cfg, 'roles', None)
    if roles_list is None and isinstance(permissions_cfg, dict):
        roles_list = permissions_cfg.get('roles')
    if isinstance(roles_list, list):
        for role_item in roles_list:
            role_item_dump = role_item
            if hasattr(role_item, 'model_dump'):
                role_item_dump = role_item.model_dump()
            elif hasattr(role_item, 'dict'):
                role_item_dump = role_item.dict()
            if isinstance(role_item_dump, dict) and str(role_item_dump.get('id')) == role_id:
                role_name = role_item_dump.get('name')
                break

    profile_name, profile_email, profile_photo = await _profile_fields(company_id, user_id, context)
    if linked_user is not None:
        if profile_name is None:
            profile_name = _get(linked_user, 'name') or None
        if profile_email is None:
            profile_email = _get(linked_user, 'email') or None

    return CurrentUser(  # type: ignore[name-defined]
        company_id=company_id,
        company_name=str(company_name),
        company_display_name=str(company_name),
        user_id=user_id,
        role=role_id,
        role_id=role_id,
        role_name=str(role_name) if role_name is not None else None,
        name=profile_name,
        email=profile_email,
        photo=profile_photo,
        permissions=permission_actions,
        permission_actions=permission_actions,
        actions=permission_actions,
        role_actions=role_actions,
        category_permissions=category_permissions,
    )


router = APIRouter(prefix='/me', tags=['current_user'])
router_me = APIRouter(prefix='/me', tags=['current_user'])
router_current_user = APIRouter(prefix='/current-user', tags=['current_user'])
router_current_user_underscore = APIRouter(prefix='/current_user', tags=['current_user'])
router_users_me = APIRouter(prefix='/users', tags=['current_user'])
router_user_me = APIRouter(prefix='/user', tags=['current_user'])
router_auth_me = APIRouter(prefix='/auth', tags=['current_user'])
router_whoami = APIRouter(prefix='/whoami', tags=['current_user'])
EXTRA_ROUTERS = (
    router_me,
    router_current_user,
    router_current_user_underscore,
    router_users_me,
    router_user_me,
    router_auth_me,
    router_whoami,
)


async def _http_current_user(*args: Any, context: Any = None, **kwargs: Any) -> Any:
    if context is not None:
        kwargs = dict(kwargs)
        kwargs.setdefault('context', context)
    return await _handle(*args, **kwargs)


__all__ = [
    'EXTRA_ROUTERS',
    '_handle',
    '_http_current_user',
    '_identity_context_from_request',
    'router',
    'router_auth_me',
    'router_current_user',
    'router_current_user_underscore',
    'router_me',
    'router_user_me',
    'router_users_me',
    'router_whoami',
]
