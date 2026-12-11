"""Self-scoped Profile API entrypoint (issue #409).

Every handler derives the tenant and identity from the authenticated principal.
No route accepts a target user id, so callers cannot address another person's
record even by guessing a URL.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Body, Depends, HTTPException

from finsight.composition.container import get_container

from ._profile_audit import _as_text, _audit_change
from ._profile_name_updates import _request_company_name, _request_name
from ._profile_ports import _get_port, _ProfilePorts
from ._profile_resolution import (
    _caller_ids,
    _profile_response,
    _read_attributes,
    _resolve_user,
)
from ._profile_validation import (
    CONTENT_TYPES,
    MAX_PHOTO_BYTES,
    PHOTO_ERROR,
    SERVICE_ERROR,
    _profile_errors,
    _validate_code,
    _validate_company_name,
    _validate_email,
    _validate_name,
    _validate_photo,
)
from ._shared import _await
from .action_permission import AuthenticatedPrincipal
from .email_change_request import EmailChangeRequest  # noqa: TC001
from .email_verify_request import EmailVerifyRequest  # noqa: TC001
from .photo_upload_request import PhotoUploadRequest  # noqa: TC001
from .photo_upload_response import PhotoUploadResponse
from .profile_response import ProfileResponse  # noqa: TC001
from .update_profile_request import UpdateProfileRequest  # noqa: TC001

if TYPE_CHECKING:
    from finsight.core.types import CompanyId

    from .api_principal import ApiPrincipal

router = APIRouter(prefix='/profile', tags=['profile'])
authenticated = AuthenticatedPrincipal()

NAME_CONFLICT_DETAIL = 'That email address is already in use.'
COMPANY_ADMIN_DETAIL = 'Only a company admin can change the company name.'
NOTHING_TO_UPDATE_DETAIL = 'Choose a profile field to update.'


def _ports() -> _ProfilePorts:
    """Collect the injected ports from the composition container."""
    container = get_container()
    return _ProfilePorts(
        identity_directory=_get_port(
            container, 'identity_directory', error='Identity directory not configured.'
        ),
        user_repository=_get_port(
            container, 'user_repository', error='User repository not configured.'
        ),
        object_storage=_get_port(
            container, 'object_storage', error='Object storage not configured.'
        ),
        audit_log=_get_port(container, 'audit_log', error='Audit log not configured.'),
        companies=_get_port(
            container, 'company_repository', error='Company repository not configured.'
        ),
    )


def _ids(principal: ApiPrincipal) -> tuple[CompanyId, str]:
    return _caller_ids(principal.company_id, principal.user_id)


async def _request_email_change(
    ports: _ProfilePorts,
    company_id: CompanyId,
    identity_id: str,
    email: str,
) -> ProfileResponse:
    """Issue a code without changing the current email or auditing yet."""
    user, _ = await _resolve_user(ports, company_id, identity_id)
    existing = await _await(ports.user_repository.get_user_by_email(company_id, email))
    if existing is not None and str(existing.id) != str(user.id):
        raise HTTPException(status_code=409, detail=NAME_CONFLICT_DETAIL)
    with _profile_errors():
        await _await(ports.identity_directory.request_email_change(company_id, identity_id, email))
    attributes = await _read_attributes(ports, company_id, identity_id)
    return await _profile_response(ports, company_id, user, attributes)


async def _verify_email(
    ports: _ProfilePorts,
    company_id: CompanyId,
    identity_id: str,
    code: str,
) -> ProfileResponse:
    """Commit a verified email in both stores and append one audit event."""
    user, _ = await _resolve_user(ports, company_id, identity_id)
    with _profile_errors():
        attributes = await _await(
            ports.identity_directory.verify_email_change(company_id, identity_id, code)
        )
    updated = await _await(ports.user_repository.set_email(company_id, user.id, attributes.email))
    if updated is None:
        raise HTTPException(status_code=500, detail='Unable to update the email.')
    await _audit_change(ports, company_id, updated, 'user.email_changed', 'email')
    return await _profile_response(ports, company_id, updated, attributes)


def _avatar_key(company_id: CompanyId, user_id: Any) -> str:
    """Build a company-scoped, stable avatar key."""
    return f'{company_id}/avatars/{user_id}'


def _metadata_value(metadata: Any, *names: str) -> Any:
    """Read a metadata value from a mapping-like object."""
    if isinstance(metadata, dict):
        for name in names:
            if name in metadata:
                return metadata[name]
        return None
    for name in names:
        value = getattr(metadata, name, None)
        if value is not None:
            return value
    return None


def _storage_failure() -> HTTPException:
    return HTTPException(status_code=502, detail=SERVICE_ERROR)


async def _upload_target(
    ports: _ProfilePorts, company_id: CompanyId, key: str, content_type: str
) -> str:
    """Issue a presigned target without touching caller state."""
    try:
        upload = await _await(
            ports.object_storage.generate_presigned_upload_url(
                company_id, key, content_type=content_type
            )
        )
    except Exception as exc:
        raise _storage_failure() from exc
    return getattr(upload, 'url', None) or str(upload)


async def _check_stored_object(ports: _ProfilePorts, company_id: CompanyId, key: str) -> None:
    """Validate the object only after the browser has uploaded it."""
    try:
        metadata = await _await(ports.object_storage.head_object(company_id, key))
    except Exception as exc:
        raise _storage_failure() from exc
    actual_type = _as_text(_metadata_value(metadata, 'content_type', 'ContentType'))
    size = _metadata_value(metadata, 'content_length', 'size_bytes', 'ContentLength')
    if actual_type not in CONTENT_TYPES or not isinstance(size, int) or size > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail=PHOTO_ERROR)


async def _record_photo(
    ports: _ProfilePorts,
    company_id: CompanyId,
    identity_id: str,
    request: PhotoUploadRequest,
) -> PhotoUploadResponse:
    """Issue a target, or confirm the uploaded object and record its key."""
    _validate_photo(request.content_type, request.size_bytes)
    user, _ = await _resolve_user(ports, company_id, identity_id)
    key = _avatar_key(company_id, user.id)
    if request.key is not None:
        if request.key != key:
            raise HTTPException(status_code=400, detail=PHOTO_ERROR)
        await _check_stored_object(ports, company_id, key)
        updated = await _await(ports.user_repository.set_photo_key(company_id, user.id, key))
        if updated is None:
            raise HTTPException(status_code=500, detail='Unable to record the photo.')
        await _audit_change(ports, company_id, updated, 'user.photo_changed', 'photo')
    upload_url = await _upload_target(ports, company_id, key, request.content_type)
    return PhotoUploadResponse(upload_url=upload_url, key=key)


async def _remove_photo(
    ports: _ProfilePorts,
    company_id: CompanyId,
    identity_id: str,
) -> ProfileResponse:
    """Delete the caller's photo and clear its recorded key."""
    user, attributes = await _resolve_user(ports, company_id, identity_id)
    if user.photo_key:
        await _await(ports.object_storage.delete_object(company_id, user.photo_key))
    updated = await _await(ports.user_repository.set_photo_key(company_id, user.id, None))
    if updated is None:
        raise HTTPException(status_code=500, detail='Unable to remove the photo.')
    await _audit_change(ports, company_id, updated, 'user.photo_removed', 'photo')
    return await _profile_response(ports, company_id, updated, attributes)


@router.get('', operation_id='get_profile')
async def get_profile(principal: ApiPrincipal = Depends(authenticated)) -> ProfileResponse:
    """Return the authenticated caller's profile."""
    ports = _ports()
    company_id, identity_id = _ids(principal)
    user, attributes = await _resolve_user(ports, company_id, identity_id)
    return await _profile_response(ports, company_id, user, attributes)


@router.patch('', operation_id='update_profile')
async def update_profile(
    request: UpdateProfileRequest = Body(...),
    principal: ApiPrincipal = Depends(authenticated),
) -> ProfileResponse:
    """Update the caller's own display name, or the company name as an admin."""
    if request.name is None and request.company_name is None:
        raise HTTPException(status_code=400, detail=NOTHING_TO_UPDATE_DETAIL)
    name = _validate_name(request.name) if request.name is not None else None
    company_name = (
        _validate_company_name(request.company_name) if request.company_name is not None else None
    )
    if company_name is not None and 'manage_settings' not in principal.role_actions:
        raise HTTPException(status_code=403, detail=COMPANY_ADMIN_DETAIL)

    ports = _ports()
    company_id, identity_id = _ids(principal)
    response: ProfileResponse | None = None
    if name is not None:
        response = await _request_name(ports, company_id, identity_id, name)
    if company_name is not None:
        response = await _request_company_name(ports, company_id, identity_id, company_name)
    assert response is not None
    return response


@router.post('/email-change', operation_id='request_profile_email_change')
async def request_email_change(
    request: EmailChangeRequest = Body(...),
    principal: ApiPrincipal = Depends(authenticated),
) -> ProfileResponse:
    """Request a six-digit code for a new email address."""
    ports = _ports()
    company_id, identity_id = _ids(principal)
    return await _request_email_change(
        ports, company_id, identity_id, _validate_email(request.email)
    )


@router.post('/email-verify', operation_id='verify_profile_email_change')
async def verify_email_change(
    request: EmailVerifyRequest = Body(...),
    principal: ApiPrincipal = Depends(authenticated),
) -> ProfileResponse:
    """Verify the code and commit the new email address."""
    ports = _ports()
    company_id, identity_id = _ids(principal)
    return await _verify_email(ports, company_id, identity_id, _validate_code(request.code))


@router.put('/photo', operation_id='issue_profile_photo_upload')
async def issue_profile_photo_upload(
    request: PhotoUploadRequest = Body(...),
    principal: ApiPrincipal = Depends(authenticated),
) -> PhotoUploadResponse:
    """Issue a short-lived upload target for a validated profile photo."""
    ports = _ports()
    company_id, identity_id = _ids(principal)
    return await _record_photo(ports, company_id, identity_id, request)


@router.delete('/photo', operation_id='delete_profile_photo')
async def delete_profile_photo(
    principal: ApiPrincipal = Depends(authenticated),
) -> ProfileResponse:
    """Remove the caller's photo and fall back to initials."""
    ports = _ports()
    company_id, identity_id = _ids(principal)
    return await _remove_photo(ports, company_id, identity_id)


__all__ = ['router']
