"""Unit tests for the current-user entrypoint."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

import finsight.composition.container as container_mod
from finsight.entrypoints.api import _current_user_profile
from finsight.entrypoints.api.current_user import CurrentUser, _handle


class _Repo:
    def __init__(self, user: Any) -> None:
        self.user = user
        self.calls: list[tuple[str, ...]] = []

    async def resolve_identity(self, identity_id: str) -> Any:
        self.calls.append(('resolve_identity', identity_id))
        return self.user

    async def get_user_by_identity_id(self, company_id: str, identity_id: str) -> Any:
        self.calls.append(('get_user_by_identity_id', company_id, identity_id))
        return self.user

    async def get_user(self, company_id: str, user_id: str) -> Any:
        self.calls.append(('get_user', company_id, user_id))
        return self.user


def test_current_user_bootstraps_company_and_role_from_verified_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = SimpleNamespace(
        id='user-1',
        company_id='company-1',
        email='admin@example.com',
        role='company_admin',
        name='Alex Admin',
    )
    repo = _Repo(user)
    monkeypatch.setattr(
        _current_user_profile,
        'get_container',
        lambda: SimpleNamespace(identity_directory=None, user_repository=repo),
    )
    monkeypatch.setattr(
        container_mod,
        'get_container',
        lambda: SimpleNamespace(identity_directory=None, user_repository=repo),
    )

    async def run() -> CurrentUser:
        class Ctx:
            # Verified token provided identity (sub) but no company/role claims.
            user_id = 'sub-1'
            company_id = None
            role = None

        return await _handle(context=Ctx())

    result = asyncio.run(run())
    assert result.company_id == 'company-1'
    assert result.role == 'company_admin'
    assert result.user_id == 'sub-1'
    assert result.name == 'Alex Admin'
    assert result.email == 'admin@example.com'
    assert repo.calls[0] == ('resolve_identity', 'sub-1')


def test_current_user_returns_permissions_from_context() -> None:
    async def run() -> CurrentUser:
        class Ctx:
            company_id = 'company-1'
            company_name = 'Acme Corp'
            role = 'audit_compliance'
            user_id = 'user-1'

        return await _handle(context=Ctx())

    result = asyncio.run(run())
    assert result.company_id == 'company-1'
    assert result.company_name == 'Acme Corp'
    assert result.role == 'audit_compliance'
    assert 'view_audit_log' in result.permissions
    assert result.category_permissions['invoice'] == ['read', 'view_original']


def test_current_user_returns_profile_fields_from_claims() -> None:
    async def run() -> CurrentUser:
        class Ctx:
            company_id = 'company-1'
            company_name = 'Acme Corp'
            role = 'audit_compliance'
            user_id = 'user-1'
            name = 'Priya Nair'
            email = 'priya@example.com'
            photo = 'https://example.test/avatar.png'

        return await _handle(context=Ctx())

    result = asyncio.run(run())
    assert result.name == 'Priya Nair'
    assert result.email == 'priya@example.com'
    assert result.photo == 'https://example.test/avatar.png'


def test_current_user_missing_identity_link_fails_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    class _EmptyRepo:
        async def resolve_identity(self, identity_id: str) -> None:
            return None

    monkeypatch.setattr(
        container_mod, 'get_container', lambda: SimpleNamespace(user_repository=_EmptyRepo())
    )

    async def run() -> CurrentUser:
        class Ctx:
            user_id = 'sub-unknown'
            company_id = None
            role = None

        return await _handle(context=Ctx())

    with pytest.raises(Exception) as exc:
        asyncio.run(run())
    assert 'company context' in str(exc.value).lower() or '403' in str(exc.value)


def test_current_user_falls_back_to_identity_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Directory:
        async def get_attributes(self, company_id: str, identity_id: str) -> object:
            assert company_id == 'company-1'
            assert identity_id == 'sub-1'
            return SimpleNamespace(
                name='Daniel Okoye',
                email='daniel@example.com',
                pending_email=None,
            )

    monkeypatch.setattr(
        _current_user_profile,
        'get_container',
        lambda: SimpleNamespace(identity_directory=Directory()),
    )

    async def run() -> CurrentUser:
        class Ctx:
            company_id = 'company-1'
            company_name = 'Acme Corp'
            role = 'audit_compliance'
            user_id = 'sub-1'

        return await _handle(context=Ctx())

    result = asyncio.run(run())
    assert result.name == 'Daniel Okoye'
    assert result.email == 'daniel@example.com'
    assert result.photo is None


def test_current_user_records_last_active_on_every_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Users pane's Last activity column is fed by ``/me``.

    The admin-only ``GET /users`` handler used to be the only writer, and it
    stamped the *caller's* row. An invitee who never opened the Users pane (all
    non-admins) therefore stayed at "Never" forever.
    """

    class _ActivityRepo:
        def __init__(self) -> None:
            self.user = SimpleNamespace(
                id='user-1',
                company_id='company-1',
                identity_id='sub-1',
                email='member@example.com',
                role='corporate_finance_planners',
                name='Member',
                status='active',
            )
            self.heartbeats: list[tuple[str, str]] = []

        async def resolve_identity(self, identity_id: str) -> Any:
            assert identity_id == 'sub-1'
            return self.user

        async def update_last_active(self, company_id: str, user_id: str) -> Any:
            self.heartbeats.append((company_id, user_id))
            return self.user

    repo = _ActivityRepo()
    container = SimpleNamespace(user_repository=repo, audit_log=None)
    monkeypatch.setattr(container_mod, 'get_container', lambda: container)
    monkeypatch.setattr(_current_user_profile, 'get_container', lambda: container)

    async def run() -> CurrentUser:
        class Ctx:
            company_id = 'company-1'
            company_name = 'Acme Corp'
            role = 'corporate_finance_planners'
            user_id = 'sub-1'

        return await _handle(context=Ctx())

    asyncio.run(run())

    assert repo.heartbeats == [('company-1', 'user-1')]


def test_current_user_survives_a_failing_last_active_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A broken activity write must never block sign-in."""

    class _FailingRepo:
        def __init__(self) -> None:
            self.user = SimpleNamespace(
                id='user-1',
                company_id='company-1',
                identity_id='sub-1',
                email='member@example.com',
                role='corporate_finance_planners',
                name='Member',
                status='active',
            )
            self.attempts = 0

        async def resolve_identity(self, identity_id: str) -> Any:
            return self.user

        async def update_last_active(self, company_id: str, user_id: str) -> Any:
            self.attempts += 1
            raise RuntimeError('database unavailable')

    repo = _FailingRepo()
    container = SimpleNamespace(user_repository=repo, audit_log=None)
    monkeypatch.setattr(container_mod, 'get_container', lambda: container)
    monkeypatch.setattr(_current_user_profile, 'get_container', lambda: container)

    async def run() -> CurrentUser:
        class Ctx:
            company_id = 'company-1'
            company_name = 'Acme Corp'
            role = 'corporate_finance_planners'
            user_id = 'sub-1'

        return await _handle(context=Ctx())

    result = asyncio.run(run())

    assert repo.attempts == 1
    assert result.company_id == 'company-1'


def test_current_user_activates_an_invited_row_even_with_complete_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A signed-in invitee stops showing as Invited (user stories 7 and 34).

    The activation used to run only on the session-bootstrap path where the
    token lacked company/role claims, so users with complete claims kept an
    ``invited`` row forever and Resend invite kept being offered for them.
    """

    class _InvitedRepo:
        def __init__(self) -> None:
            self.user = SimpleNamespace(
                id='user-1',
                company_id='company-1',
                identity_id='sub-1',
                email='invitee@example.com',
                role='corporate_finance_planners',
                name='Invitee',
                status='invited',
            )
            self.updates: list[dict[str, Any]] = []

        async def resolve_identity(self, identity_id: str) -> Any:
            assert identity_id == 'sub-1'
            return self.user

        async def get_user_by_identity_id(self, company_id: str, identity_id: str) -> Any:
            return self.user

        async def update_user(self, company_id: str, user_id: str, **fields: Any) -> Any:
            self.updates.append({'company_id': company_id, 'user_id': user_id, **fields})
            self.user.status = 'active'
            return self.user

    class _AuditLog:
        def __init__(self) -> None:
            self.entries: list[dict[str, Any]] = []

        async def append(self, **kwargs: Any) -> None:
            self.entries.append(kwargs)

    repo = _InvitedRepo()
    audit_log = _AuditLog()
    container = SimpleNamespace(user_repository=repo, audit_log=audit_log)
    monkeypatch.setattr(container_mod, 'get_container', lambda: container)
    monkeypatch.setattr(_current_user_profile, 'get_container', lambda: container)

    async def run() -> CurrentUser:
        class Ctx:
            company_id = 'company-1'
            company_name = 'Acme Corp'
            role = 'corporate_finance_planners'
            user_id = 'sub-1'

        return await _handle(context=Ctx())

    result = asyncio.run(run())

    assert repo.updates == [{'company_id': 'company-1', 'user_id': 'user-1', 'status': 'active'}]
    assert [entry['action'] for entry in audit_log.entries] == ['user.activated']
    assert result.company_id == 'company-1'
