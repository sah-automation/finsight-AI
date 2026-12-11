"""Best-effort profile fields for the current-user contract (issue #409)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from finsight.composition.container import get_container
from finsight.core.logging import get_logger

from ._current_user_0 import _get
from ._shared import _await

_LOGGER = get_logger(__name__)

if TYPE_CHECKING:
    from finsight.domain.entities.user import User


def _claim(context: Any, *names: str) -> str | None:
    """Read an optional identity claim from the authenticated context."""
    value = _get(context, *names)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


async def _user_for(
    container: Any, company_id: str, identity_id: str | None, email: str | None
) -> User | None:
    """Find the linked user row without ever crossing the tenant boundary."""
    repository = getattr(container, 'user_repository', None)
    if repository is None or not identity_id:
        return None
    get_by_identity = getattr(repository, 'get_user_by_identity_id', None)
    if callable(get_by_identity):
        user = await _await(get_by_identity(company_id, identity_id))
        if user is not None:
            return cast('User', user)
    get_by_email = getattr(repository, 'get_user_by_email', None)
    if callable(get_by_email) and email:
        return cast('User', await _await(get_by_email(company_id, email)))
    return None


async def _photo_url(container: Any, company_id: str, user: User | None) -> str | None:
    """Render a short-lived avatar URL without persisting it in the contract."""
    key = getattr(user, 'photo_key', None) if user is not None else None
    if not key:
        return None
    storage = getattr(container, 'object_storage', None)
    generate = getattr(storage, 'generate_presigned_download_url', None)
    if not callable(generate):
        return None
    presigned = await _await(generate(company_id, key))
    return getattr(presigned, 'url', None) or (str(presigned) or None)


async def _record_activity(user: User | None) -> None:
    """Stamp the caller's last_active timestamp on every session resolution.

    ``/me`` runs on each application load, so it is the only place every role
    touches. The Users pane's admin-only list endpoint used to own this write,
    which meant non-admin members (who never open Settings) never advanced
    past "Never". Best-effort: a failed write must not block sign-in.
    """
    if user is None:
        return
    user_id = getattr(user, 'id', None)
    company_id = getattr(user, 'company_id', None)
    if user_id is None or company_id is None:
        return
    try:
        container = get_container()
    except Exception:  # noqa: BLE001 - defensive: no container means no heartbeat
        return
    repository = getattr(container, 'user_repository', None)
    update = getattr(repository, 'update_last_active', None)
    if not callable(update):
        return
    try:
        await _await(update(company_id, user_id))
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning('Last-active update failed (%s).', type(exc).__name__)


async def _profile_fields(
    company_id: str, identity_id: str | None, context: Any
) -> tuple[str | None, str | None, str | None]:
    """Return optional name, email and photo for the shell's user contract.

    Claims win so the response stays useful even without a linked user row; the
    identity-directory port fills the gaps. All fields remain optional, so an
    older session or an unavailable provider never breaks sign-in.
    """
    name = _claim(context, 'name', 'display_name', 'displayName')
    email = _claim(context, 'email', 'mail', 'user_email')
    photo = _claim(context, 'photo', 'picture', 'photo_url')
    try:
        container = get_container()
        if (name is None or email is None) and identity_id:
            directory = getattr(container, 'identity_directory', None)
            read = getattr(directory, 'get_attributes', None)
            if callable(read):
                attributes = await _await(read(company_id, identity_id))
                name = name or _claim(attributes, 'name')
                email = email or _claim(attributes, 'email')
        if photo is None:
            user = await _user_for(container, company_id, identity_id, email)
            photo = await _photo_url(container, company_id, user)
    except Exception as exc:  # noqa: BLE001
        # Optional enrichment must never turn a successful sign-in into an error,
        # and provider errors can contain personal data, so only the type is logged.
        _LOGGER.warning('Current-user profile enrichment failed (%s).', type(exc).__name__)
    return name, email, photo


__all__ = ['_profile_fields']
