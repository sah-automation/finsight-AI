"""Name and company-name profile mutations (issue #409)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException

from ._profile_audit import _audit_change, _audit_company_change
from ._profile_resolution import _profile_response, _resolve_user
from ._profile_validation import _profile_errors
from ._shared import _await

if TYPE_CHECKING:
    from finsight.core.types import CompanyId

    from ._profile_ports import _ProfilePorts
    from .profile_response import ProfileResponse


async def _request_name(
    ports: _ProfilePorts,
    company_id: CompanyId,
    identity_id: str,
    name: str,
) -> ProfileResponse:
    """Commit the name in both stores and append one audit event."""
    user, _ = await _resolve_user(ports, company_id, identity_id)
    with _profile_errors():
        attributes = await _await(ports.identity_directory.set_name(company_id, identity_id, name))
    updated = await _await(ports.user_repository.update_name(company_id, user.id, name))
    if updated is None:
        raise HTTPException(status_code=500, detail='Unable to update the profile.')
    await _audit_change(ports, company_id, updated, 'user.name_changed', 'name')
    return await _profile_response(ports, company_id, updated, attributes)


async def _request_company_name(
    ports: _ProfilePorts,
    company_id: CompanyId,
    identity_id: str,
    company_name: str,
) -> ProfileResponse:
    """Rename the caller's company and append one audit event."""
    user, attributes = await _resolve_user(ports, company_id, identity_id)
    updated = await _await(ports.companies.update_company(company_id, name=company_name))
    if updated is None:
        raise HTTPException(status_code=500, detail='Unable to update the company.')
    await _audit_company_change(ports, company_id, user, company_name)
    return await _profile_response(ports, company_id, user, attributes)
