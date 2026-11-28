"""Resolve and render the authenticated caller's profile."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from fastapi import HTTPException

from finsight.core.logging import get_logger
from finsight.core.types import CompanyId, UserId

from ._profile_validation import _profile_errors
from ._shared import _await
from .profile_response import ProfileResponse
from .user_helpers import ROLE_NAMES

_LOGGER = get_logger(__name__)

if TYPE_CHECKING:
    from finsight.domain.entities.user import User
    from finsight.domain.value_objects.identity_attributes import IdentityAttributes

    from ._profile_ports import _ProfilePorts


async def _read_attributes(
    ports: _ProfilePorts, company_id: CompanyId, identity_id: str
) -> IdentityAttributes:
    """Read directory attributes, translating provider failures."""
    with _profile_errors():
        attributes = await _await(ports.identity_directory.get_attributes(company_id, identity_id))
    return cast('IdentityAttributes', attributes)


async def _resolve_user(
    ports: _ProfilePorts, company_id: CompanyId, identity_id: str
) -> tuple[User, IdentityAttributes]:
    """Find the caller's row by identity id, backfilling it once by email."""
    attributes = await _read_attributes(ports, company_id, identity_id)
    user = await _await(ports.user_repository.get_user_by_identity_id(company_id, identity_id))
    if user is None:
        user = await _await(ports.user_repository.get_user_by_email(company_id, attributes.email))
        if user is None:
            raise HTTPException(status_code=404, detail='Profile is not available.')
        user = await _await(ports.user_repository.link_identity(company_id, user.id, identity_id))
    if user is None:
        raise HTTPException(status_code=500, detail='Unable to link the caller identity.')
    return user, attributes


async def _photo_url(ports: _ProfilePorts, company_id: CompanyId, key: str) -> str | None:
    """Render a short-lived download URL for a recorded photo."""
    try:
        presigned = await _await(
            ports.object_storage.generate_presigned_download_url(company_id, key)
        )
    except Exception as exc:  # noqa: BLE001
        # Storage errors may contain object keys or signed URLs, so only the
        # exception type is logged.
        _LOGGER.warning('Unable to render the profile photo URL (%s).', type(exc).__name__)
        return None
    return getattr(presigned, 'url', None) or (str(presigned) or None)


async def _company_name(ports: _ProfilePorts, company_id: CompanyId) -> str:
    """Read the company display name, falling back to its id."""
    repo = ports.companies
    if repo is None:
        return str(company_id)
    get_company = getattr(repo, 'get_company', None)
    if not callable(get_company):
        return str(company_id)
    company = await _await(get_company(company_id))
    if company is None:
        return str(company_id)
    name = getattr(company, 'name', None)
    return str(name).strip() if name else str(company_id)


async def _profile_response(
    ports: _ProfilePorts,
    company_id: CompanyId,
    user: User,
    attributes: IdentityAttributes,
) -> ProfileResponse:
    """Build the public profile shape from directory and user-row state."""
    photo_url = None
    if user.photo_key:
        photo_url = await _photo_url(ports, company_id, user.photo_key)
    role = str(user.role)
    return ProfileResponse(
        name=attributes.name,
        email=attributes.email,
        company_name=await _company_name(ports, company_id),
        role=role,
        role_name=ROLE_NAMES.get(role, role),
        photo_url=photo_url,
        email_pending=attributes.pending_email is not None,
    )


def _caller_ids(company_id: str, identity_id: str | None) -> tuple[CompanyId, str]:
    """Return the tenant and immutable identity claim from the principal."""
    if not identity_id:
        raise HTTPException(status_code=403, detail='Authenticated identity is required.')
    return CompanyId(company_id), identity_id


def _user_id(user: User) -> UserId:
    """Expose the linked row's user id for audit records."""
    return UserId(str(user.id))
