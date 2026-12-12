"""API entrypoint for users management (Phase 2.6)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException

from finsight.core.types import Role, UserId
from finsight.domain.entities.user import UserStatus

from ._shared import _await
from ._user_account_state import (
    _disable_provider_account,
    _enable_provider_account,
    _sync_provider_role,
)
from ._user_deletion import (
    _audit_user_deleted,
    _check_delete_eligible,
    _delete_provider_account,
)
from ._user_invitations import (
    _audit_user_invited,
    _deliver_invitation,
    _resend_invitation,
)
from ._user_lifecycle_audit import _audit_user_state_change
from ._user_self_action import _check_self_action
from .action_permission import ActionPermission
from .mfa_reset_response import MfaResetResponse
from .user_helpers import (
    _build_user_list_item,
    _build_user_response,
    _check_email_conflict,
    _check_invited_status,
    _check_mfa_reset_eligible,
    _check_role_limit,
    _check_seat_limit,
    _get_audit_log,
    _get_company_id,
    _get_seat_limits,
    _get_user_id,
    _get_user_or_404,
    _get_user_repo,
    _get_valid_roles,
    _resolve_config,
    _validate_role,
)
from .user_list_response import UserListResponse
from .user_request import InviteUserRequest, UpdateUserRequest  # noqa: TC001
from .user_response import UserResponse  # noqa: TC001

if TYPE_CHECKING:
    from .api_principal import ApiPrincipal

router = APIRouter(prefix='/users', tags=['users'])
# All endpoints require manage_users permission (Company Admin only)
users_dependency = ActionPermission('manage_users')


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
    current_identity_id = _get_user_id(principal)

    # Look up the current user's row ID by their Cognito sub (identity_id).
    # This ensures is_current_user works even when the user hasn't linked
    # their identity yet (identity_id is NULL or email-shaped).
    current_user = None
    if current_identity_id is not None:
        current_user = await _await(
            user_repo.get_user_by_identity_id(company_id, str(current_identity_id))
        )
        # Update last_active for the current user on each users list request.
        if current_user is not None:
            await _await(user_repo.update_last_active(company_id, current_user.id))
    current_user_row_id = current_user.id if current_user is not None else None

    users = await _await(user_repo.list_users(company_id))
    seat_usage = len(users)

    items = [
        _build_user_list_item(user, current_user_row_id, str(current_identity_id)) for user in users
    ]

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
        502: {'description': 'Invitation delivery failed'},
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
    _validate_role(request.role, config)

    # Check seat limit
    await _check_seat_limit(user_repo, company_id, seat_limit)

    # Check role limit
    await _check_role_limit(user_repo, company_id, request.role, role_limits)

    # Check if user already exists
    await _check_email_conflict(user_repo, company_id, request.email)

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

    user = await _deliver_invitation(user_repo, company_id, user)
    await _audit_user_invited(_get_audit_log(), company_id, _get_user_id(principal), user)
    return _build_user_response(user)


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
    """Update a user's role, email or status."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)

    # Validate role if provided
    if request.role is not None:
        config = _resolve_config()
        _validate_role(request.role, config)

    # Check if user exists
    existing = await _get_user_or_404(user_repo, company_id, target_user_id)

    # If changing email, check for conflicts
    if request.email is not None and request.email != existing.email:
        await _check_email_conflict(user_repo, company_id, request.email)

    existing_status = str(getattr(existing.status, 'value', existing.status))
    new_role = request.role
    role_changed = new_role is not None and new_role != str(existing.role)
    reactivating = request.status == 'active' and existing_status != 'active'
    deactivating = request.status == 'inactive' and existing_status != 'inactive'

    # If changing role, check role limit (but allow if user already has that role)
    if role_changed and new_role is not None:
        config = _resolve_config()
        _, role_limits = _get_seat_limits(config)
        await _check_role_limit(user_repo, company_id, new_role, role_limits)

    # Provider first: the row must not claim a state the provider contradicts.
    if deactivating:
        _check_self_action(
            target_user_id,
            _get_user_id(principal),
            getattr(existing, 'identity_id', None),
        )
        await _disable_provider_account(existing, company_id)
    if reactivating:
        await _enable_provider_account(existing, company_id)

    # Update user
    updated = await _await(
        user_repo.update_user(
            company_id,
            target_user_id,
            email=request.email,
            role=Role(request.role) if request.role is not None else None,
            status=UserStatus(request.status) if request.status is not None else None,
        )
    )

    if updated is None:
        raise HTTPException(status_code=404, detail='User not found.')

    if role_changed:
        # The provider account is keyed by its sign-in address, which an email
        # edit does not move; align the group under the address it still uses.
        managed_roles = tuple(sorted(_get_valid_roles(_resolve_config())))
        await _sync_provider_role(
            updated,
            company_id,
            managed_roles,
            email=str(existing.email),
        )

    if deactivating:
        await _audit_user_state_change(
            _get_audit_log(), company_id, _get_user_id(principal), 'user.deactivated', updated
        )
    elif reactivating:
        await _audit_user_state_change(
            _get_audit_log(), company_id, _get_user_id(principal), 'user.reactivated', updated
        )

    return _build_user_response(updated)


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

    # Check if user exists
    existing = await _get_user_or_404(user_repo, company_id, target_user_id)

    # Prevent self-deactivation, matching either the row id or the provider
    # subject that production principals carry.
    _check_self_action(target_user_id, current_user_id, getattr(existing, 'identity_id', None))

    # Provider first: disabling the provider account is what actually blocks
    # sign-in, so the row must not be marked inactive until that succeeded.
    await _disable_provider_account(existing, company_id)

    # Delete user (soft delete via repository)
    deleted = await _await(user_repo.delete_user(company_id, target_user_id))
    if not deleted:
        raise HTTPException(status_code=404, detail='User not found.')

    await _audit_user_state_change(
        _get_audit_log(), company_id, current_user_id, 'user.deactivated', existing
    )


@router.delete(
    '/{user_id}/permanent',
    operation_id='permanently_delete_user',
    status_code=204,
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        404: {'description': 'User not found'},
        409: {'description': 'Conflict - only inactive users can be deleted'},
        502: {'description': 'Provider account deletion failed'},
    },
)
async def permanently_delete_user(
    user_id: str,
    principal: ApiPrincipal = Depends(users_dependency),
) -> None:
    """Permanently delete an inactive user and free their seat."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)
    current_user_id = _get_user_id(principal)

    existing = await _get_user_or_404(user_repo, company_id, target_user_id)
    _check_delete_eligible(existing, current_user_id)

    # Provider first: a surviving account would block re-inviting the address.
    await _delete_provider_account(existing, company_id)

    deleted = await _await(user_repo.permanently_delete_user(company_id, target_user_id))
    if not deleted:
        raise HTTPException(status_code=404, detail='User not found.')

    await _audit_user_deleted(_get_audit_log(), company_id, current_user_id, existing)


@router.post(
    '/{user_id}/reset-mfa',
    operation_id='reset_user_mfa',
    responses={
        403: {'description': 'Forbidden - requires manage_users permission'},
        404: {'description': 'User not found'},
        409: {
            'description': (
                'Conflict - MFA reset only applies to Company Admin and Executive Leadership roles'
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
    existing = await _get_user_or_404(user_repo, company_id, target_user_id)

    # Check if user has a role eligible for MFA reset
    user_role = str(existing.role)
    _check_mfa_reset_eligible(user_role)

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
        502: {'description': 'Invitation delivery failed'},
    },
)
async def resend_user_invite(
    user_id: str,
    principal: ApiPrincipal = Depends(users_dependency),
) -> None:
    """Resend the provider sign-in invitation for an invited user."""
    user_repo = _get_user_repo()
    company_id = _get_company_id(principal)
    target_user_id = UserId(user_id)

    # Check if user exists and is in invited status
    existing = await _get_user_or_404(user_repo, company_id, target_user_id)
    _check_invited_status(existing)

    existing = await _resend_invitation(user_repo, company_id, existing)
    await _audit_user_invited(_get_audit_log(), company_id, _get_user_id(principal), existing)


__all__ = ['router']
