"""Validate invitation code endpoint."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from finsight.composition import build_container
from finsight.core.config import get_config
from finsight.core.types import CompanyId, UserId
from finsight.domain.entities.user import UserStatus

from ._current_user_0 import (
    _context_lookup,
    _extract_context_and_ids,
)

router = APIRouter(prefix='/auth', tags=['auth'])


class ValidateInvitation(BaseModel):
    invitation_code: str


def _resolve_company_id(context: Any) -> str:
    company_id_raw = _context_lookup(
        context, 'company_id', 'companyId', 'company', 'tenant_id', 'tenantId', 'tenant'
    )
    if company_id_raw is None:
        raise HTTPException(status_code=403, detail='Authenticated company context is required.')
    return str(company_id_raw)


def _resolve_user_id(context: Any) -> str:
    user_id_raw = _context_lookup(context, 'user_id', 'userId', 'uid', 'id', 'sub')
    if user_id_raw is None:
        raise HTTPException(status_code=403, detail='Authenticated user context is required.')
    return str(user_id_raw)


async def _get_user_by_invitation(user_repo: Any, company_id: str, invitation_code: str) -> Any:
    user = await user_repo.get_user_by_invitation_code(CompanyId(company_id), invitation_code)
    if user is None:
        raise HTTPException(status_code=404, detail='Invalid or expired invitation code.')
    return user


def _verify_user_match(user: Any, user_id: str) -> None:
    if str(user.id) != user_id:
        raise HTTPException(
            status_code=403, detail='Invitation code does not match authenticated user.'
        )


def _check_invitation_not_expired(user: Any) -> None:
    if user.invitation_expires_at is not None and user.invitation_expires_at < datetime.now(UTC):
        raise HTTPException(status_code=410, detail='Invitation code has expired.')


async def _activate_user(user_repo: Any, company_id: str, user_id: str) -> Any:
    updated_user = await user_repo.update_user(
        CompanyId(company_id),
        UserId(user_id),
        status=UserStatus.ACTIVE,
    )
    await user_repo.clear_invitation_code(CompanyId(company_id), UserId(user_id))
    return updated_user


@router.post('/validate-invitation')
async def validate_invitation(
    request: ValidateInvitation,
    context: Any = None,
) -> dict[str, Any]:
    """Validate an invitation code and activate the user as company admin."""
    context, _ = _extract_context_and_ids(context=context)
    company_id = _resolve_company_id(context)
    user_id = _resolve_user_id(context)

    config = get_config()
    container = build_container(config)

    try:
        user_repo = container.user_repository

        user = await _get_user_by_invitation(user_repo, company_id, request.invitation_code)
        _verify_user_match(user, user_id)
        _check_invitation_not_expired(user)
        updated_user = await _activate_user(user_repo, company_id, user_id)

        return {
            'success': True,
            'message': 'Invitation validated successfully. User activated as company admin.',
            'user_id': str(updated_user.id) if updated_user else user_id,
        }
    finally:
        await container.close()


__all__ = ['ValidateInvitation', 'router', 'validate_invitation']
