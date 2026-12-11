"""Shared helpers for users API (Phase 2.6)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from fastapi import HTTPException

from finsight.composition.container import get_container
from finsight.core.config import get_config, load_config
from finsight.core.config.loader import ConfigError
from finsight.core.types import CompanyId, Role, UserId

from ._shared import _await
from .user_list_response import UserListItem
from .user_response import UserResponse

if TYPE_CHECKING:
    from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning
    from finsight.domain.ports.user_repository import UserRepository
    from finsight.domain.ports.verification_code_sender import VerificationCodeSender

    from .api_principal import ApiPrincipal


# Role display names
ROLE_NAMES: dict[str, str] = {
    'executive_leadership': 'Executive Leadership',
    'corporate_finance_planners': 'Corporate Finance & Planners',
    'audit_compliance': 'Audit & Compliance',
    'company_admin': 'Company Admin',
}

# Roles eligible for MFA reset (from permissions.yaml / spec)
MFA_RESET_ELIGIBLE_ROLES: set[str] = {
    'company_admin',
    'executive_leadership',
}


def _get_valid_roles(config: Any) -> set[str]:
    """Get valid roles from config."""
    access_config = getattr(config, 'access', None)
    if access_config is None:
        return {
            'executive_leadership',
            'corporate_finance_planners',
            'audit_compliance',
            'company_admin',
        }
    roles = getattr(access_config, 'roles', None)
    if roles is None:
        return {
            'executive_leadership',
            'corporate_finance_planners',
            'audit_compliance',
            'company_admin',
        }
    return set(roles)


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


def _get_email_sender() -> VerificationCodeSender:
    """Get the email delivery port from the container."""
    container = get_container()
    sender = getattr(container, 'verification_code_sender', None)
    if sender is None:
        raise HTTPException(status_code=500, detail='Email delivery is not configured.')
    return cast('VerificationCodeSender', sender)


def _get_user_provisioning() -> CognitoUserProvisioning:
    """Get the provider user-provisioning port from the container."""
    container = get_container()
    provisioning = getattr(container, 'cognito_user_provisioning', None)
    if provisioning is None:
        raise HTTPException(status_code=500, detail='User provisioning is not configured.')
    return cast('CognitoUserProvisioning', provisioning)


def _get_audit_log() -> Any | None:
    """Return the audit log when configured; invitation audit is best-effort."""
    return getattr(get_container(), 'audit_log', None)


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
            'corporate_finance_planners': 4,
            'audit_compliance': 2,
            'company_admin': 1,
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


def _validate_role(role: str, config: Any) -> None:
    """Validate that role is a known role."""
    valid_roles = _get_valid_roles(config)
    if role not in valid_roles:
        raise HTTPException(
            status_code=422,
            detail=f'Invalid role: {role}. Valid roles: {sorted(valid_roles)}',
        )


def _build_user_response(user: Any) -> UserResponse:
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


def _build_user_list_item(
    user: Any,
    current_user_id: UserId | None,
    current_identity_id: str | None = None,
) -> UserListItem:
    """Convert a User entity to UserListItem."""
    role_id = str(user.role)
    identity_id = getattr(user, 'identity_id', None)
    if current_identity_id and identity_id:
        is_current_user = str(identity_id) == str(current_identity_id)
    else:
        is_current_user = current_user_id is not None and str(user.id) == str(current_user_id)
    return UserListItem(
        user_id=str(user.id),
        email=user.email,
        name=getattr(user, 'name', None),
        role=role_id,
        role_name=ROLE_NAMES.get(role_id, role_id),
        mfa_status=user.mfa_status.value
        if hasattr(user.mfa_status, 'value')
        else str(user.mfa_status),
        status=user.status.value if hasattr(user.status, 'value') else str(user.status),
        last_active=user.last_active,
        is_current_user=is_current_user,
    )


async def _check_role_limit(
    user_repo: UserRepository,
    company_id: CompanyId,
    role: str,
    role_limits: dict[str, int],
) -> None:
    """Check if role limit would be exceeded, raise 409 if so."""
    role_limit = role_limits.get(role, 0)
    role_count = await _await(user_repo.count_users_by_role(company_id, Role(role)))
    if role_count >= role_limit:
        role_name = ROLE_NAMES.get(role, role)
        raise HTTPException(
            status_code=409,
            detail=f'Role limit of {role_limit} for {role_name} reached.',
        )


async def _check_seat_limit(
    user_repo: UserRepository,
    company_id: CompanyId,
    seat_limit: int,
) -> None:
    """Check if seat limit would be exceeded, raise 409 if so."""
    total_users = await _await(user_repo.count_all_users(company_id))
    if total_users >= seat_limit:
        raise HTTPException(
            status_code=409,
            detail=f'Maximum seat limit of {seat_limit} reached. Cannot invite more users.',
        )


async def _check_email_conflict(
    user_repo: UserRepository,
    company_id: CompanyId,
    email: str,
) -> None:
    """Check if email already exists in company, raise 409 if so."""
    existing = await _await(user_repo.get_user_by_email(company_id, email))
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f'User with email {email} already exists in this company.',
        )


async def _get_user_or_404(
    user_repo: UserRepository,
    company_id: CompanyId,
    user_id: UserId,
) -> Any:
    """Get user or raise 404."""
    existing = await _await(user_repo.get_user(company_id, user_id))
    if existing is None:
        raise HTTPException(status_code=404, detail='User not found.')
    return existing


def _check_mfa_reset_eligible(user_role: str) -> None:
    """Check if user role is eligible for MFA reset, raise 409 if not."""
    if user_role not in MFA_RESET_ELIGIBLE_ROLES:
        raise HTTPException(
            status_code=409,
            detail='MFA reset only applies to Company Admin and Executive Leadership roles.',
        )


def _check_self_action(target_user_id: UserId, current_user_id: UserId) -> None:
    """Check if action targets self, raise 409 if so."""
    if str(target_user_id) == str(current_user_id):
        raise HTTPException(
            status_code=409,
            detail='Cannot deactivate your own account.',
        )


def _check_invited_status(user: Any) -> None:
    """Check if user has invited status, raise 409 if not."""
    user_status = user.status.value if hasattr(user.status, 'value') else str(user.status)
    if user_status != 'invited':
        raise HTTPException(
            status_code=409,
            detail='Can only resend invitation for users with invited status.',
        )


__all__ = [
    'MFA_RESET_ELIGIBLE_ROLES',
    'ROLE_NAMES',
    '_build_user_list_item',
    '_build_user_response',
    '_check_email_conflict',
    '_check_invited_status',
    '_check_mfa_reset_eligible',
    '_check_role_limit',
    '_check_seat_limit',
    '_check_self_action',
    '_get_audit_log',
    '_get_company_id',
    '_get_seat_limits',
    '_get_user_id',
    '_get_user_or_404',
    '_get_user_provisioning',
    '_get_user_repo',
    '_resolve_config',
    '_validate_role',
]
