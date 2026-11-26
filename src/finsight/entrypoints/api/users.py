"""API entrypoint for users management (Phase 2.6)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException

from finsight.composition.container import get_container
from finsight.core.config import get_config, load_config
from finsight.core.config.loader import ConfigError
from finsight.core.types import CompanyId, Role, UserId

from ._shared import _await
from .action_permission import ActionPermission
from .users_response import (
    InviteUserRequest,
    MfaResetResponse,
    UpdateUserRequest,
    UserListItem,
    UserListResponse,
    UserResponse,
)

if TYPE_CHECKING:
    from finsight.domain.ports.user_repository import UserRepository

    from .api_principal import ApiPrincipal

router = APIRouter(prefix='/users', tags=['users'])
# All endpoints require manage_users permission (System Admin only)
users_dependency = ActionPermission('manage_users')


# Role display names
ROLE_NAMES: dict[str, str] = {
    'executive_leadership': 'Executive Leadership',
    'corporate_finance_planners': 'Corporate Finance & Planners',
    'audit_compliance': 'Audit & Compliance',
    'system_admin': 'System Admin',
}

# Valid roles from config
VALID_ROLES: set[str] = {
    'executive_leadership',
    'corporate_finance_planners',
    'audit_compliance',
    'system_admin',
}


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


def _get_user_repo() -> UserRepository:
    """Get the user repository from the container."""
    container = get_container()
    repo = getattr(container, 'user_repository', None)
    if repo is None:
        raise HTTPException(status_code=500, detail='User repository not configured.')
    return repo  # type: ignore[no-any-return]


def _get_seat_limits(config: Any) -> tuple[int, dict[str, int]]:
    """Get seat limit and role limits from config."""
    access_config = getattr(config, 'access', None)
    if access_config is None:
        raise HTTPException(status_code=500, detail='Access configuration not found.')

    seat_limit = getattr(access_config, 'seat_limit', 10)
    role_limits = getattr(
        access_config,
        'role_limits',
        {
            'executive_leadership': 3,
            'corporate_finance_planners': 3,
            'audit_compliance': 2,
            'system_admin': 2,
        },
    )
    return seat_limit, role_limits


def _get_company_id(principal: ApiPrincipal) -> CompanyId:
    """Extract company_id from principal."""
    return CompanyId(principal.company_id)


def _get_user_id(principal: ApiPrincipal) -> UserId:
    """Extract user_id from principal."""
    user_id = principal.user_id
    if user_id is None:
        raise HTTPException(status_code=403, detail='User ID not found in identity.')
    return UserId(user_id)


def _validate_role(role: str) -> None:
    """Validate that role is a known role."""
    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=422,
            detail=f'Invalid role: {role}. Valid roles: {sorted(VALID_ROLES)}',
        )


def _build_user_list_item(user: Any, current_user_id: UserId | None) -> UserResponse:
    """Convert a User entity to UserResponse."""
    role_id = str(user.role)
    return UserResponse(
        contract_version=1,
        user_id=str(user.id),
        email=user.email,
        role=role_id,
        role_name=ROLE_NAMES.get(role_id, role_id),
        mfa_status=user.mfa_status.value
        if hasattr(user.mfa_status, 'value')
        else str(user.mfa_status),
        status=user.status.value if hasattr(user.status, 'value') else str(user.status),
        last_active=user.last_active,
        created_at=user.created_at,
    )


def _build_user_list_item_simple(user: Any, current_user_id: UserId | None) -> UserResponse:
    """Convert a User entity to UserResponse for list."""
    role_id = str(user.role)
    return UserResponse(
        contract_version=1,
        user_id=str(user.id),
        email=user.email,
        role=role_id,
        role_name=ROLE_NAMES.get(role_id, role_id),
        mfa_status=user.mfa_status.value
        if hasattr(user.mfa_status, 'value')
        else str(user.mfa_status),
        status=user.status.value if hasattr(user.status, 'value') else str(user.status),
        last_active=user.last_active,
        created_at=user.created_at,
    )


@router.get(
    '',
    operation_id='list_users',
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
    },
)
async def list_users(
    principal: ApiPrincipal = Depends(users_dependency),
) -> UserListResponse:
    """List all users in the company with seat limit info."""
    config = _resolve_config()
    user_repo = _get_user_repo()
    seat_limit, role_limits = _get_seat_limits(config)

    company_id = _get_company_id(principal)
    current_user_id = _get_user_id(principal)

    users = await _await(user_repo.list_users(company_id))
    seat_usage = len(users)

    items = []
    for user in users:
        role_id = str(user.role)
        item = UserListItem(
            user_id=str(user.id),
            email=user.email,
            role=role_id,
            role_name=ROLE_NAMES.get(role_id, role_id),
            mfa_status=user.mfa_status.value
            if hasattr(user.mfa_status, 'value')
            else str(user.mfa_status),
            status=user.status.value if hasattr(user.status, 'value') else str(user.status),
            last_active=user.last_active,
            is_current_user=str(user.id) == str(current_user_id),
        )
        items.append(item)

    return UserListResponse(
        contract_version=1,
        items=items,
        seat_limit=seat_limit,
        seat_usage=seat_usage,
        role_limits=role_limits,
    )


@router.post(
    '',
    operation_id='invite_user',
    status_code=201,
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        409: {
            'description': 'Conflict - seat limit or role limit reached, or email already exists'
        },
        422: {'description': 'Validation error - invalid role or email format'},
    },
)
async def invite_user(
    principal: ApiPrincipal = Depends(users_dependency),
    request: InviteUserRequest = Body(...),
) -> UserResponse:
    """Invite a new user (up to seat limit)."""
    config = _resolve_config()
    user_repo = _get_user_repo()
    seat_limit, role_limits = _get_seat_limits(config)

    company_id = _get_company_id(principal)

    # Validate role
    _validate_role(request.role)

    # Check seat limit
    total_users = await _await(user_repo.count_all_users(company_id))
    if total_users >= seat_limit:
        raise HTTPException(
            status_code=409,
            detail=f'Maximum seat limit of {seat_limit} reached. Cannot invite more users.',
        )

    # Check role limit
    role_limit = role_limits.get(request.role, 0)
    role_count = await _await(user_repo.count_users_by_role(company_id, Role(request.role)))
    if role_count >= role_limit:
        role_name = ROLE_NAMES.get(request.role, request.role)
        raise HTTPException(
            status_code=409,
            detail=f'Role limit of {role_limit} for {role_name} reached.',
        )

    # Check if user already exists
    existing = await _await(user_repo.get_user_by_email(company_id, request.email))
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f'User with email {request.email} already exists in this company.',
        )

    # Create user
    user_id = UserId(str(uuid4()))
    user = await _await(
        user_repo.create_user(
            company_id,
            user_id,
            request.email,
            Role(request.role),
        )
    )

    return _build_user_list_item_simple(user, None)


@router.patch(
    '/{user_id}',
    operation_id='update_user',
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        404: {'description': 'User not found'},
        409: {'description': 'Conflict - role limit reached or email already exists'},
        422: {'description': 'Validation error - invalid role or email format'},
    },
)
async def update_user(
    user_id: str,
    principal: ApiPrincipal = Depends(users_dependency),
    request: UpdateUserRequest = Body(...),
) -> UserResponse:
    """Update a user's role or email."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)

    # Validate role if provided
    if request.role is not None:
        _validate_role(request.role)

    # Check if user exists
    existing = await _await(user_repo.get_user(company_id, target_user_id))
    if existing is None:
        raise HTTPException(status_code=404, detail='User not found.')

    # If changing email, check for conflicts
    if request.email is not None and request.email != existing.email:
        email_conflict = await _await(user_repo.get_user_by_email(company_id, request.email))
        if email_conflict is not None:
            raise HTTPException(
                status_code=409,
                detail=f'User with email {request.email} already exists.',
            )

    # If changing role, check role limit (but allow if user already has that role)
    if request.role is not None and request.role != str(existing.role):
        config = _resolve_config()
        _, role_limits = _get_seat_limits(config)
        role_limit = role_limits.get(request.role, 0)
        role_count = await _await(user_repo.count_users_by_role(company_id, Role(request.role)))
        if role_count >= role_limit:
            role_name = ROLE_NAMES.get(request.role, request.role)
            raise HTTPException(
                status_code=409,
                detail=f'Role limit of {role_limit} for {role_name} reached.',
            )

    # Update user
    updated = await _await(
        user_repo.update_user(
            company_id,
            target_user_id,
            email=request.email,
            role=Role(request.role) if request.role is not None else None,
        )
    )

    if updated is None:
        raise HTTPException(status_code=404, detail='User not found.')

    return _build_user_list_item_simple(updated, None)


@router.delete(
    '/{user_id}',
    operation_id='deactivate_user',
    status_code=204,
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        404: {'description': 'User not found'},
        409: {'description': 'Conflict - cannot deactivate own account'},
    },
)
async def deactivate_user(
    user_id: str,
    principal: ApiPrincipal = Depends(users_dependency),
) -> None:
    """Deactivate a user (soft delete - preserves data)."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)
    current_user_id = _get_user_id(principal)

    # Prevent self-deactivation
    if str(target_user_id) == str(current_user_id):
        raise HTTPException(
            status_code=409,
            detail='Cannot deactivate your own account.',
        )

    # Check if user exists
    existing = await _await(user_repo.get_user(company_id, target_user_id))
    if existing is None:
        raise HTTPException(status_code=404, detail='User not found.')

    # Delete user (soft delete via repository)
    deleted = await _await(user_repo.delete_user(company_id, target_user_id))
    if not deleted:
        raise HTTPException(status_code=404, detail='User not found.')


@router.post(
    '/{user_id}/reset-mfa',
    operation_id='reset_user_mfa',
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        404: {'description': 'User not found'},
        409: {
            'description': (
                'Conflict - MFA reset only applies to System Admin and Executive Leadership roles'
            )
        },
    },
)
async def reset_user_mfa(
    user_id: str,
    principal: ApiPrincipal = Depends(users_dependency),
) -> MfaResetResponse:
    """Reset MFA for a user, requiring setup at next sign-in."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)

    # Check if user exists
    existing = await _await(user_repo.get_user(company_id, target_user_id))
    if existing is None:
        raise HTTPException(status_code=404, detail='User not found.')

    # Check if user has a role that requires MFA (System Admin, Executive Leadership)
    # Per issue: applies to System Admin + Executive Leadership roles
    user_role = str(existing.role)
    if user_role not in ('system_admin', 'executive_leadership'):
        raise HTTPException(
            status_code=409,
            detail='MFA reset only applies to System Admin and Executive Leadership roles.',
        )

    # Reset MFA
    updated = await _await(user_repo.reset_mfa(company_id, target_user_id))
    if updated is None:
        raise HTTPException(status_code=404, detail='User not found.')

    return MfaResetResponse(
        message='MFA has been reset. User must set up MFA at next sign-in.',
        requires_setup_at_next_signin=True,
    )


@router.post(
    '/{user_id}/resend-invite',
    operation_id='resend_user_invite',
    status_code=204,
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        404: {'description': 'User not found'},
        409: {'description': 'Conflict - user is not in invited status'},
    },
)
async def resend_user_invite(
    user_id: str,
    principal: ApiPrincipal = Depends(users_dependency),
) -> None:
    """Resend invitation email for a user."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)

    # Check if user exists and is in invited status
    existing = await _await(user_repo.get_user(company_id, target_user_id))
    if existing is None:
        raise HTTPException(status_code=404, detail='User not found.')

    user_status = (
        existing.status.value if hasattr(existing.status, 'value') else str(existing.status)
    )
    if user_status != 'invited':
        raise HTTPException(
            status_code=409,
            detail='Can only resend invitation for users with invited status.',
        )

    # Resend invite
    sent = await _await(user_repo.resend_invite(company_id, target_user_id))
    if not sent:
        raise HTTPException(status_code=409, detail='Failed to resend invitation.')


__all__ = ['router']
