"""Contract tests for the users management API endpoints (GET/POST/PATCH/DELETE /users)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.core.config import reset_config
from finsight.core.errors import (
    CognitoError,
    EmailDeliveryError,
    InvitationNotResendableError,
    InvitationRecipientNotFoundError,
)
from finsight.core.security.cognito_password import validate_cognito_password
from finsight.core.types import Role
from finsight.domain.entities.user import MfaStatus, User, UserStatus
from finsight.entrypoints.api import user_helpers, users
from finsight.entrypoints.api.app import create_app

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
USER = '8e1a0000-0000-4000-8000-000000000001'
# Company Admin role has manage_users permission
HEADERS_ADMIN = {'x-company-id': COMPANY, 'x-user-id': USER, 'x-role': 'company_admin'}
# Other roles should be forbidden
HEADERS_EXECUTIVE = {'x-company-id': COMPANY, 'x-user-id': USER, 'x-role': 'executive_leadership'}
HEADERS_FINANCE = {
    'x-company-id': COMPANY,
    'x-user-id': USER,
    'x-role': 'corporate_finance_planners',
}
HEADERS_AUDIT = {'x-company-id': COMPANY, 'x-user-id': USER, 'x-role': 'audit_compliance'}

OTHER_COMPANY = '7e1a0000-0000-4000-8000-000000000002'
OTHER_USER = '8e1a0000-0000-4000-8000-000000000002'
HEADERS_OTHER_ADMIN = {
    'x-company-id': OTHER_COMPANY,
    'x-user-id': OTHER_USER,
    'x-role': 'company_admin',
}


class _FakeUserRepository:
    """Fake user store for testing."""

    def __init__(self, users_list: list[User] | None = None) -> None:
        self._users: dict[str, User] = {}
        if users_list:
            for u in users_list:
                self._users[str(u.id)] = u

    def _get_company_key(self, company_id: Any) -> str:
        return str(company_id)

    async def list_users(self, company_id: Any) -> list[User]:
        company_key = self._get_company_key(company_id)
        return [u for u in self._users.values() if str(u.company_id) == company_key]

    async def get_user(self, company_id: Any, user_id: Any) -> User | None:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user and str(user.company_id) == company_key:
            return user
        return None

    async def get_user_by_email(self, company_id: Any, email: str) -> User | None:
        company_key = self._get_company_key(company_id)
        for user in self._users.values():
            if str(user.company_id) == company_key and user.email == email:
                return user
        return None

    async def create_user(self, company_id: Any, user_id: Any, email: str, role: Role) -> User:
        user = User(
            id=user_id,
            company_id=company_id,
            email=email,
            role=role,
            mfa_status=MfaStatus.NOT_SET_UP,
            status=UserStatus.INVITED,
        )
        self._users[str(user_id)] = user
        return user

    async def link_identity(self, company_id: Any, user_id: Any, identity_id: str) -> User | None:
        user = await self.get_user(company_id, user_id)
        if user is None:
            return None
        if user.identity_id:
            return user
        updated = replace(user, identity_id=identity_id)
        self._users[str(user_id)] = updated
        return updated

    async def repair_identity_link(
        self, company_id: Any, user_id: Any, identity_id: str
    ) -> User | None:
        user = await self.get_user(company_id, user_id)
        if user is None:
            return None
        current = user.identity_id
        if current and '@' not in current:
            return None
        updated = replace(user, identity_id=identity_id)
        self._users[str(user_id)] = updated
        return updated

    async def permanently_delete_user(self, company_id: Any, user_id: Any) -> bool:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user is None or str(user.company_id) != company_key:
            return False
        del self._users[str(user_id)]
        return True

    async def update_user(
        self,
        company_id: Any,
        user_id: Any,
        email: str | None = None,
        role: Role | None = None,
        status: UserStatus | None = None,
    ) -> User | None:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user is None or str(user.company_id) != company_key:
            return None
        updated = replace(
            user,
            email=email if email is not None else user.email,
            role=role if role is not None else user.role,
            status=status if status is not None else user.status,
        )
        self._users[str(user_id)] = updated
        return updated

    async def delete_user(self, company_id: Any, user_id: Any) -> bool:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user is None or str(user.company_id) != company_key:
            return False
        if user.status == UserStatus.INACTIVE:
            return False
        self._users[str(user_id)] = replace(user, status=UserStatus.INACTIVE)
        return True

    async def reset_mfa(self, company_id: Any, user_id: Any) -> User | None:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user is None or str(user.company_id) != company_key:
            return None
        updated = User(
            id=user.id,
            company_id=user.company_id,
            email=user.email,
            role=user.role,
            mfa_status=MfaStatus.REQUIRED_NOT_SETUP,
            status=user.status,
            last_active=user.last_active,
            created_at=user.created_at,
        )
        self._users[str(user_id)] = updated
        return updated

    async def resend_invite(self, company_id: Any, user_id: Any) -> bool:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user is None or str(user.company_id) != company_key:
            return False
        return user.status == UserStatus.INVITED

    async def count_users_by_role(self, company_id: Any, role: Role) -> int:
        company_key = self._get_company_key(company_id)
        return sum(
            1 for u in self._users.values() if str(u.company_id) == company_key and u.role == role
        )

    async def count_all_users(self, company_id: Any) -> int:
        company_key = self._get_company_key(company_id)
        return sum(1 for u in self._users.values() if str(u.company_id) == company_key)

    async def get_user_by_identity_id(self, company_id: Any, identity_id: str) -> User | None:
        company_key = self._get_company_key(company_id)
        for user in self._users.values():
            if (
                str(user.company_id) == company_key
                and getattr(user, 'identity_id', None) == identity_id
            ):
                return user
        return None

    async def update_last_active(self, company_id: Any, user_id: Any) -> User | None:
        company_key = self._get_company_key(company_id)
        user = self._users.get(str(user_id))
        if user is None or str(user.company_id) != company_key:
            return None
        updated = replace(user, last_active=datetime.now(UTC))
        self._users[str(user_id)] = updated
        return updated

    async def resolve_identity(self, identity_id: str) -> User | None:
        matches = [
            u for u in self._users.values() if getattr(u, 'identity_id', None) == identity_id
        ]
        return matches[0] if len(matches) == 1 else None


class _FakeEmailSender:
    """Records invitations handed to the email delivery port."""

    def __init__(self, *, fail: bool = False) -> None:
        self.invitations: list[str] = []
        self._fail = fail

    async def send_invitation(self, *, email: str) -> None:
        if self._fail:
            raise EmailDeliveryError('provider detail that must not leak')
        self.invitations.append(email)


class _FakeUserProvisioning:
    """Records provider provisioning calls without reaching a provider."""

    def __init__(
        self,
        *,
        subject: str | None = 'sub-new',
        create_failure: Exception | None = None,
        lookup_subject: str | None = None,
        resend_subject: str | None = None,
        resend_failure: Exception | None = None,
        delete_result: bool = True,
        delete_failure: Exception | None = None,
        disable_result: bool = True,
        disable_failure: Exception | None = None,
        enable_result: bool = True,
        enable_failure: Exception | None = None,
        role_update_result: bool = True,
        role_update_failure: Exception | None = None,
    ) -> None:
        self.subject = subject
        self.create_failure = create_failure
        self.lookup_subject_result = lookup_subject
        self.resend_subject = resend_subject if resend_subject is not None else subject
        self.resend_failure = resend_failure
        self.delete_result = delete_result
        self.delete_failure = delete_failure
        self.disable_result = disable_result
        self.disable_failure = disable_failure
        self.enable_result = enable_result
        self.enable_failure = enable_failure
        self.role_update_result = role_update_result
        self.role_update_failure = role_update_failure
        self.created: list[dict[str, Any]] = []
        self.resent: list[str] = []
        self.looked_up: list[str] = []
        self.deleted: list[str] = []
        self.deleted_company_ids: list[str] = []
        self.disabled: list[str] = []
        self.enabled: list[str] = []
        self.role_updates: list[dict[str, Any]] = []

    async def create_user(
        self,
        email: str,
        company_id: Any,
        temporary_password: str | None = None,
        role: str | None = None,
    ) -> str | None:
        self.created.append(
            {
                'email': email,
                'company_id': str(company_id),
                'temporary_password': temporary_password,
                'role': role,
            }
        )
        if self.create_failure is not None:
            raise self.create_failure
        return self.subject

    async def lookup_subject(self, email: str) -> str | None:
        self.looked_up.append(email)
        return self.lookup_subject_result

    async def resend_invitation(self, email: str) -> str | None:
        self.resent.append(email)
        if self.resend_failure is not None:
            raise self.resend_failure
        return self.resend_subject

    async def delete_user(self, email: str, company_id: Any) -> bool:
        self.deleted.append(email)
        self.deleted_company_ids.append(str(company_id))
        if self.delete_failure is not None:
            raise self.delete_failure
        return self.delete_result

    async def disable_user(self, email: str, company_id: Any) -> bool:
        self.disabled.append(email)
        if self.disable_failure is not None:
            raise self.disable_failure
        return self.disable_result

    async def enable_user(self, email: str, company_id: Any) -> bool:
        self.enabled.append(email)
        if self.enable_failure is not None:
            raise self.enable_failure
        return self.enable_result

    async def update_role(
        self,
        email: str,
        company_id: Any,
        role: str,
        *,
        managed_roles: tuple[str, ...] = (),
    ) -> bool:
        self.role_updates.append(
            {
                'email': email,
                'company_id': str(company_id),
                'role': role,
                'managed_roles': managed_roles,
            }
        )
        if self.role_update_failure is not None:
            raise self.role_update_failure
        return self.role_update_result


class _FakeAuditLog:
    """Records audit entries and can fail without leaking provider text."""

    def __init__(self, *, fail: bool = False) -> None:
        self.entries: list[dict[str, Any]] = []
        self._fail = fail

    async def append(self, company_id: Any = None, **kwargs: Any) -> None:
        if self._fail:
            raise RuntimeError('audit detail that must not leak')
        self.entries.append({'company_id': company_id, **kwargs})


def _client(
    monkeypatch: pytest.MonkeyPatch,
    repository: _FakeUserRepository,
    sender: _FakeEmailSender | None = None,
    provisioning: _FakeUserProvisioning | None = None,
    audit_log: _FakeAuditLog | None = None,
) -> TestClient:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    container = SimpleNamespace(
        user_repository=repository,
        verification_code_sender=sender or _FakeEmailSender(),
        cognito_user_provisioning=provisioning or _FakeUserProvisioning(),
        audit_log=audit_log or _FakeAuditLog(),
    )
    monkeypatch.setattr(user_helpers, 'get_container', lambda: container)
    app = FastAPI()
    app.include_router(users.router)
    return TestClient(app)


def _make_user(
    user_id: str = 'user-1',
    company_id: str = COMPANY,
    email: str = 'test@example.com',
    role: str = 'company_admin',
    mfa_status: MfaStatus = MfaStatus.NOT_SET_UP,
    status: UserStatus = UserStatus.INVITED,
    name: str | None = None,
    identity_id: str | None = None,
) -> User:
    return User(
        id=user_id,
        company_id=company_id,
        email=email,
        role=Role(role),
        mfa_status=mfa_status,
        status=status,
        name=name,
        identity_id=identity_id,
    )


def test_list_users_returns_empty_when_no_users(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.get('/users', headers=HEADERS_ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body['contract_version'] == 1
    assert body['role_change_propagation_seconds'] == 60
    assert body['items'] == []
    assert body['seat_limit'] == 20
    assert body['seat_usage'] == 0
    assert body['role_limits'] == {
        'executive_leadership': 3,
        'corporate_finance_planners': 4,
        'audit_compliance': 2,
        'company_admin': 1,
    }
    reset_config()


def test_list_users_returns_users_with_correct_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    # Use the same user ID as in HEADERS_ADMIN for the current user test
    current_user_id = '8e1a0000-0000-4000-8000-000000000001'
    user1 = replace(
        _make_user(
            current_user_id, email='alice@example.com', role='company_admin', name='Alice Anderson'
        ),
        identity_id=USER,
    )
    user2 = _make_user(
        'user-2', email='bob@example.com', role='executive_leadership', name='Bob Baker'
    )
    repo = _FakeUserRepository([user1, user2])
    client = _client(monkeypatch, repo)

    response = client.get('/users', headers=HEADERS_ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body['contract_version'] == 1
    assert len(body['items']) == 2
    assert body['seat_usage'] == 2

    # Check first user (current user)
    alice = next(item for item in body['items'] if item['email'] == 'alice@example.com')
    assert alice['user_id'] == current_user_id
    assert alice['role'] == 'company_admin'
    assert alice['role_name'] == 'Company Admin'
    assert alice['mfa_status'] == 'not_set_up'
    assert alice['status'] == 'invited'
    assert alice['name'] == 'Alice Anderson'
    assert alice['is_current_user'] is True  # Matches x-user-id header

    # Check second user
    bob = next(item for item in body['items'] if item['email'] == 'bob@example.com')
    assert bob['user_id'] == 'user-2'
    assert bob['role'] == 'executive_leadership'
    assert bob['role_name'] == 'Executive Leadership'
    assert bob['name'] == 'Bob Baker'


def test_current_user_badge_uses_identity_id_when_linked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    linked = replace(_make_user(USER, email='alice@example.com'), identity_id='sub-1')
    other = _make_user('user-2', email='bob@example.com')
    repo = _FakeUserRepository([linked, other])
    client = _client(monkeypatch, repo)
    headers = {**HEADERS_ADMIN, 'x-user-id': 'sub-1'}

    response = client.get('/users', headers=headers)

    assert response.status_code == 200
    alice = next(item for item in response.json()['items'] if item['email'] == 'alice@example.com')
    bob = next(item for item in response.json()['items'] if item['email'] == 'bob@example.com')
    assert alice['is_current_user'] is True
    assert bob['is_current_user'] is False
    reset_config()


def test_invite_user_returns_201_and_user(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 201
    body = response.json()
    assert body['contract_version'] == 1
    assert body['email'] == 'newuser@example.com'
    assert body['role'] == 'executive_leadership'
    assert body['role_name'] == 'Executive Leadership'
    assert body['mfa_status'] == 'not_set_up'
    assert body['status'] == 'invited'
    assert body['user_id'] is not None
    reset_config()


def test_invite_creates_provider_account_links_identity_and_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning(subject='sub-invited')
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, sender, provisioning, audit_log)

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 201
    assert len(provisioning.created) == 1
    call = provisioning.created[0]
    assert call['email'] == 'newuser@example.com'
    assert call['company_id'] == COMPANY
    assert call['role'] == 'executive_leadership'
    validate_cognito_password(call['temporary_password'])

    created_id = response.json()['user_id']
    stored = repo._users[created_id]
    assert stored.identity_id == 'sub-invited'
    assert stored.status == UserStatus.INVITED

    # The provider email is the credential; the application must not send one.
    assert sender.invitations == []

    assert len(audit_log.entries) == 1
    entry = audit_log.entries[0]
    assert entry['action'] == 'user.invited'
    assert entry['actor_id'] == USER
    assert entry['resource_type'] == 'user'
    assert entry['resource_id'] == created_id
    assert entry['details'] == {'role': 'executive_leadership'}
    assert entry['detail_display_text'] == 'Invited as Executive Leadership'
    serialized = repr(entry)
    assert 'newuser@example.com' not in serialized
    assert call['temporary_password'] not in serialized
    reset_config()


def test_invite_existing_provider_account_links_the_existing_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    provisioning = _FakeUserProvisioning(subject=None, lookup_subject='sub-existing')
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.post(
        '/users',
        json={'email': 'existing@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 201
    assert provisioning.looked_up == ['existing@example.com']
    stored = repo._users[response.json()['user_id']]
    assert stored.identity_id == 'sub-existing'
    reset_config()


def test_invite_provider_failure_removes_the_row_and_returns_502(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    repo = _FakeUserRepository()
    provisioning = _FakeUserProvisioning(create_failure=CognitoError('provider detail'))
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, provisioning=provisioning, audit_log=audit_log)

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 502
    assert 'provider detail' not in response.text
    assert 'provider detail' not in caplog.text
    assert repo._users == {}
    assert audit_log.entries == []
    reset_config()


def test_invite_retry_after_a_failure_succeeds_for_the_same_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    failing = _FakeUserProvisioning(create_failure=CognitoError('provider detail'))
    retry = _FakeUserProvisioning(subject='sub-retry')
    payload = {'email': 'newuser@example.com', 'role': 'executive_leadership'}

    failed = _client(monkeypatch, repo, provisioning=failing).post(
        '/users', json=payload, headers=HEADERS_ADMIN
    )
    assert failed.status_code == 502

    succeeded = _client(monkeypatch, repo, provisioning=retry).post(
        '/users', json=payload, headers=HEADERS_ADMIN
    )

    assert succeeded.status_code == 201
    assert succeeded.json()['email'] == 'newuser@example.com'
    assert len(repo._users) == 1
    assert repo._users[succeeded.json()['user_id']].identity_id == 'sub-retry'
    reset_config()


def test_invite_existing_account_without_a_subject_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    provisioning = _FakeUserProvisioning(subject=None, lookup_subject=None)
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 502
    assert repo._users == {}
    reset_config()


def test_invite_audit_failure_does_not_undo_a_delivered_invitation(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    repo = _FakeUserRepository()
    provisioning = _FakeUserProvisioning(subject='sub-invited')
    client = _client(
        monkeypatch,
        repo,
        provisioning=provisioning,
        audit_log=_FakeAuditLog(fail=True),
    )

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 201
    assert len(repo._users) == 1
    assert 'audit detail' not in caplog.text
    reset_config()


def test_invite_user_at_seat_limit_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    # Create 20 users (seat limit in test config)
    users_list = [
        _make_user(f'user-{i}', email=f'user{i}@example.com', role='executive_leadership')
        for i in range(20)
    ]
    repo = _FakeUserRepository(users_list)
    client = _client(monkeypatch, repo)

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 409
    body = response.json()
    assert 'Maximum seat limit' in body['detail']
    reset_config()


def test_invite_user_at_role_limit_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    # Create 5 executive_leadership users (role limit is 5 in test config)
    users_list = [
        _make_user(f'user-{i}', email=f'exec{i}@example.com', role='executive_leadership')
        for i in range(5)
    ]
    repo = _FakeUserRepository(users_list)
    client = _client(monkeypatch, repo)

    response = client.post(
        '/users',
        json={'email': 'newexec@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 409
    body = response.json()
    assert 'Role limit' in body['detail']
    assert 'Executive Leadership' in body['detail']
    reset_config()


def test_invite_user_duplicate_email_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='existing@example.com', role='company_admin')
    repo = _FakeUserRepository([user])
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, sender, provisioning)

    response = client.post(
        '/users',
        json={'email': 'existing@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 409
    body = response.json()
    assert 'already exists' in body['detail']
    assert provisioning.created == []
    assert sender.invitations == []
    reset_config()


def test_invite_user_invalid_role_returns_422(monkeypatch: pytest.MonkeyPatch) -> None:
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, _FakeUserRepository(), provisioning=provisioning)

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'invalid_role'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 422
    body = response.json()
    assert 'Invalid role' in body['detail']
    assert provisioning.created == []
    reset_config()


def test_update_user_role_returns_200(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', role='executive_leadership')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.patch(
        '/users/user-1',
        json={'role': 'company_admin'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 200
    body = response.json()
    assert body['role'] == 'company_admin'
    assert body['role_name'] == 'Company Admin'
    assert body['email'] == 'alice@example.com'
    reset_config()


def test_update_user_email_returns_200(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', role='company_admin')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.patch(
        '/users/user-1',
        json={'email': 'alice.new@example.com'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 200
    body = response.json()
    assert body['email'] == 'alice.new@example.com'
    assert body['role'] == 'company_admin'
    reset_config()


def test_update_user_nonexistent_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.patch(
        '/users/nonexistent',
        json={'role': 'company_admin'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 404
    body = response.json()
    assert 'not found' in body['detail'].lower()
    reset_config()


def test_update_user_email_conflict_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    user1 = _make_user('user-1', email='alice@example.com', role='company_admin')
    user2 = _make_user('user-2', email='bob@example.com', role='executive_leadership')
    repo = _FakeUserRepository([user1, user2])
    client = _client(monkeypatch, repo)

    response = client.patch(
        '/users/user-1',
        json={'email': 'bob@example.com'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 409
    body = response.json()
    assert 'already exists' in body['detail']
    reset_config()


def test_update_user_role_limit_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    # 5 executive_leadership users already (limit is 5 in test config)
    users_list = [
        _make_user(f'user-{i}', email=f'exec{i}@example.com', role='executive_leadership')
        for i in range(5)
    ]
    # Add one company_admin user to promote
    users_list.append(_make_user('user-3', email='admin@example.com', role='company_admin'))
    repo = _FakeUserRepository(users_list)
    client = _client(monkeypatch, repo)

    response = client.patch(
        '/users/user-3',
        json={'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 409
    body = response.json()
    assert 'Role limit' in body['detail']
    reset_config()


def test_deactivate_user_returns_204(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', role='executive_leadership')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.delete('/users/user-1', headers=HEADERS_ADMIN)

    print(f'Response status: {response.status_code}')
    print(f'Response body: {response.json() if response.status_code != 204 else "No content"}')

    assert response.status_code == 204
    # The row survives with inactive status so past audit activity stays linked.
    get_response = client.get('/users', headers=HEADERS_ADMIN)
    items = get_response.json()['items']
    assert len(items) == 1
    assert items[0]['user_id'] == 'user-1'
    assert items[0]['status'] == 'inactive'
    assert items[0]['email'] == 'alice@example.com'
    reset_config()


def test_reactivate_user_returns_200_with_active_status(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.patch('/users/user-1', json={'status': 'active'}, headers=HEADERS_ADMIN)

    assert response.status_code == 200
    assert response.json()['status'] == 'active'
    assert response.json()['email'] == 'alice@example.com'
    reset_config()


def test_reactivate_is_company_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    other = _make_user(OTHER_USER, company_id=OTHER_COMPANY, status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([other])
    client = _client(monkeypatch, repo)

    denied = client.patch(f'/users/{OTHER_USER}', json={'status': 'active'}, headers=HEADERS_ADMIN)
    assert denied.status_code == 404

    allowed = client.patch(
        f'/users/{OTHER_USER}', json={'status': 'active'}, headers=HEADERS_OTHER_ADMIN
    )
    assert allowed.status_code == 200
    assert allowed.json()['status'] == 'active'
    reset_config()


def test_deactivate_self_returns_409(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(USER, email='admin@example.com', role='company_admin')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.delete(f'/users/{USER}', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    body = response.json()
    assert 'own account' in body['detail']
    reset_config()


def test_deactivate_self_by_identity_subject_returns_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Production principals carry the Cognito subject while the row keeps its
    # own id; matching only the row id would let an admin deactivate themselves
    # and disable their own provider account.
    user = _make_user('row-1', email='admin@example.com', identity_id=USER)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/row-1', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'own account' in response.json()['detail']
    assert provisioning.disabled == []
    assert repo._users['row-1'].status == UserStatus.INVITED
    reset_config()


def test_patch_deactivate_self_by_identity_subject_returns_409(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('row-1', email='admin@example.com', identity_id=USER)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.patch('/users/row-1', json={'status': 'inactive'}, headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'own account' in response.json()['detail']
    assert provisioning.disabled == []
    assert repo._users['row-1'].status == UserStatus.INVITED
    reset_config()


def test_deactivate_nonexistent_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.delete('/users/nonexistent', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    body = response.json()
    assert 'not found' in body['detail'].lower()
    reset_config()


def test_deactivate_disables_the_provider_account(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(
        'user-1',
        email='alice@example.com',
        role='executive_leadership',
        status=UserStatus.ACTIVE,
    )
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/user-1', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert provisioning.disabled == ['alice@example.com']
    assert client.get('/users', headers=HEADERS_ADMIN).json()['items'][0]['status'] == 'inactive'
    reset_config()


def test_deactivate_provider_failure_returns_502_and_keeps_the_user_active(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    user = _make_user(
        'user-1',
        email='alice@example.com',
        role='executive_leadership',
        status=UserStatus.ACTIVE,
    )
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(
        disable_failure=CognitoError('provider detail that must not leak')
    )
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/user-1', headers=HEADERS_ADMIN)

    assert response.status_code == 502
    assert 'provider detail' not in response.text
    assert 'provider detail' not in caplog.text
    assert client.get('/users', headers=HEADERS_ADMIN).json()['items'][0]['status'] == 'active'
    reset_config()


def test_reactivate_enables_the_provider_account(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.patch('/users/user-1', json={'status': 'active'}, headers=HEADERS_ADMIN)

    assert response.status_code == 200
    assert provisioning.enabled == ['alice@example.com']
    assert response.json()['status'] == 'active'
    reset_config()


def test_reactivate_missing_provider_account_returns_502_and_stays_inactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(enable_result=False)
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.patch('/users/user-1', json={'status': 'active'}, headers=HEADERS_ADMIN)

    assert response.status_code == 502
    assert client.get('/users', headers=HEADERS_ADMIN).json()['items'][0]['status'] == 'inactive'
    reset_config()


def test_reactivate_provider_failure_returns_502_and_stays_inactive(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(
        enable_failure=CognitoError('provider detail that must not leak')
    )
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.patch('/users/user-1', json={'status': 'active'}, headers=HEADERS_ADMIN)

    assert response.status_code == 502
    assert 'provider detail' not in response.text
    assert 'provider detail' not in caplog.text
    reset_config()


def test_deactivate_records_an_audit_event(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.ACTIVE)
    repo = _FakeUserRepository([user])
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, audit_log=audit_log)

    response = client.delete('/users/user-1', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert [entry['action'] for entry in audit_log.entries] == ['user.deactivated']
    entry = audit_log.entries[0]
    assert entry['resource_type'] == 'user'
    assert entry['resource_id'] == 'user-1'
    assert entry['actor_id'] == USER
    assert entry['detail_display_text'] == 'Deactivated the user account.'
    assert 'alice@example.com' not in str(entry)
    reset_config()


def test_patch_deactivate_records_an_audit_event(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.ACTIVE)
    repo = _FakeUserRepository([user])
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, audit_log=audit_log)

    response = client.patch('/users/user-1', json={'status': 'inactive'}, headers=HEADERS_ADMIN)

    assert response.status_code == 200
    assert [entry['action'] for entry in audit_log.entries] == ['user.deactivated']
    reset_config()


def test_reactivate_records_an_audit_event(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, audit_log=audit_log)

    response = client.patch('/users/user-1', json={'status': 'active'}, headers=HEADERS_ADMIN)

    assert response.status_code == 200
    assert [entry['action'] for entry in audit_log.entries] == ['user.reactivated']
    assert audit_log.entries[0]['detail_display_text'] == 'Reactivated the user account.'
    reset_config()


def test_edit_without_a_status_change_records_no_state_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='alice@example.com', role='company_admin')
    repo = _FakeUserRepository([user])
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, audit_log=audit_log)

    response = client.patch(
        '/users/user-1',
        json={'email': 'alice2@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 200
    assert audit_log.entries == []
    reset_config()


def test_audit_failure_does_not_undo_a_deactivation(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    user = _make_user('user-1', email='alice@example.com', status=UserStatus.ACTIVE)
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo, audit_log=_FakeAuditLog(fail=True))

    response = client.delete('/users/user-1', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert client.get('/users', headers=HEADERS_ADMIN).json()['items'][0]['status'] == 'inactive'
    assert 'audit detail' not in caplog.text
    reset_config()


def test_update_user_role_syncs_the_provider_role(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='alice@example.com', role='executive_leadership')
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.patch('/users/user-1', json={'role': 'company_admin'}, headers=HEADERS_ADMIN)

    assert response.status_code == 200
    assert provisioning.role_updates == [
        {
            'email': 'alice@example.com',
            'company_id': COMPANY,
            'role': 'company_admin',
            'managed_roles': (
                'audit_compliance',
                'company_admin',
                'corporate_finance_planners',
                'executive_leadership',
            ),
        }
    ]
    reset_config()


def test_update_user_role_provider_failure_does_not_undo_the_role(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    user = _make_user('user-1', email='alice@example.com', role='executive_leadership')
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(
        role_update_failure=CognitoError('provider detail that must not leak')
    )
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.patch('/users/user-1', json={'role': 'company_admin'}, headers=HEADERS_ADMIN)

    assert response.status_code == 200
    assert response.json()['role'] == 'company_admin'
    assert 'provider detail' not in caplog.text
    reset_config()


def test_reset_mfa_returns_200_for_company_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='admin@example.com', role='company_admin')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.post('/users/user-1/reset-mfa', headers=HEADERS_ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body['message'] == 'MFA has been reset. User must set up MFA at next sign-in.'
    assert body['requires_setup_at_next_signin'] is True
    reset_config()


def test_reset_mfa_returns_200_for_executive_leadership(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='exec@example.com', role='executive_leadership')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.post('/users/user-1/reset-mfa', headers=HEADERS_ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body['requires_setup_at_next_signin'] is True
    reset_config()


def test_reset_mfa_returns_409_for_other_roles(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='finance@example.com', role='corporate_finance_planners')
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    response = client.post('/users/user-1/reset-mfa', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    body = response.json()
    assert 'MFA reset only applies' in body['detail']
    reset_config()


def test_reset_mfa_nonexistent_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.post('/users/nonexistent/reset-mfa', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    reset_config()


def test_resend_invite_asks_the_provider_to_reissue_without_app_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(
        'user-1',
        email='invited@example.com',
        role='executive_leadership',
        status=UserStatus.INVITED,
    )
    repo = _FakeUserRepository([user])
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning(subject='sub-invited')
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, sender, provisioning, audit_log)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert provisioning.resent == ['invited@example.com']
    assert sender.invitations == []
    assert len(audit_log.entries) == 1
    assert audit_log.entries[0]['action'] == 'user.invited'
    assert audit_log.entries[0]['resource_id'] == 'user-1'
    assert audit_log.entries[0]['detail_display_text'] == 'Invited as Executive Leadership'
    reset_config()


def test_resend_invite_links_an_existing_provider_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(
        'user-1',
        email='invited@example.com',
        role='executive_leadership',
        status=UserStatus.INVITED,
    )
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(subject=None, resend_subject='sub-existing')
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert repo._users['user-1'].identity_id == 'sub-existing'
    reset_config()


def test_resend_invite_repairs_an_invited_row_without_a_provider_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(
        'user-1',
        email='invited@example.com',
        role='executive_leadership',
        status=UserStatus.INVITED,
    )
    repo = _FakeUserRepository([user])
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning(
        subject='sub-repaired',
        resend_failure=InvitationRecipientNotFoundError(),
    )
    client = _client(monkeypatch, repo, sender, provisioning)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert len(provisioning.created) == 1
    assert provisioning.created[0]['email'] == 'invited@example.com'
    assert provisioning.created[0]['company_id'] == COMPANY
    assert provisioning.created[0]['role'] == 'executive_leadership'
    validate_cognito_password(provisioning.created[0]['temporary_password'])
    assert repo._users['user-1'].identity_id == 'sub-repaired'
    assert sender.invitations == []
    reset_config()


def test_resend_invite_is_company_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    other = _make_user(
        OTHER_USER,
        company_id=OTHER_COMPANY,
        email='other@example.com',
        status=UserStatus.INVITED,
    )
    repo = _FakeUserRepository([other])
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, sender, provisioning)

    denied = client.post(f'/users/{OTHER_USER}/resend-invite', headers=HEADERS_ADMIN)
    assert denied.status_code == 404
    assert provisioning.resent == []
    assert sender.invitations == []

    allowed = client.post(f'/users/{OTHER_USER}/resend-invite', headers=HEADERS_OTHER_ADMIN)
    assert allowed.status_code == 204
    assert provisioning.resent == ['other@example.com']
    assert sender.invitations == []
    reset_config()


def test_resend_invite_returns_409_for_active_user_without_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(
        'user-1', email='active@example.com', role='executive_leadership', status=UserStatus.ACTIVE
    )
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, _FakeUserRepository([user]), sender, provisioning)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'invited status' in response.json()['detail']
    assert provisioning.resent == []
    assert sender.invitations == []
    reset_config()


def test_resend_invite_returns_409_when_the_provider_cannot_reissue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='invited@example.com', status=UserStatus.INVITED)
    provisioning = _FakeUserProvisioning(
        resend_failure=InvitationNotResendableError('provider detail')
    )
    client = _client(monkeypatch, _FakeUserRepository([user]), provisioning=provisioning)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'invited status' in response.json()['detail']
    assert 'provider detail' not in response.text
    reset_config()


def test_resend_invite_nonexistent_returns_404_without_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sender = _FakeEmailSender()
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, _FakeUserRepository(), sender, provisioning)

    response = client.post('/users/nonexistent/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    assert provisioning.resent == []
    assert sender.invitations == []
    reset_config()


def test_resend_invite_delivery_failure_is_not_leaked(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    user = _make_user('user-1', email='invited@example.com', status=UserStatus.INVITED)
    provisioning = _FakeUserProvisioning(
        resend_failure=CognitoError('provider detail that must not leak')
    )
    client = _client(monkeypatch, _FakeUserRepository([user]), provisioning=provisioning)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 502
    assert 'provider detail' not in response.text
    assert 'provider detail' not in caplog.text
    reset_config()


def test_permanent_delete_removes_an_inactive_user_and_their_provider_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='former@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    audit_log = _FakeAuditLog()
    client = _client(monkeypatch, repo, provisioning=provisioning, audit_log=audit_log)

    response = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert provisioning.deleted == ['former@example.com']
    assert provisioning.deleted_company_ids == [COMPANY]
    # The seat is freed: the row no longer appears in the Users pane.
    items = client.get('/users', headers=HEADERS_ADMIN).json()['items']
    assert items == []
    assert [entry['action'] for entry in audit_log.entries] == ['user.deleted']
    assert audit_log.entries[0]['resource_id'] == 'user-1'
    assert 'former@example.com' not in str(audit_log.entries[0])
    reset_config()


def test_permanent_delete_frees_the_address_for_a_new_invitation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='former@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo)

    deleted = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)
    assert deleted.status_code == 204

    reinvited = client.post(
        '/users',
        json={'email': 'former@example.com', 'role': 'corporate_finance_planners'},
        headers=HEADERS_ADMIN,
    )

    assert reinvited.status_code == 201
    assert reinvited.json()['email'] == 'former@example.com'
    reset_config()


def test_permanent_delete_rejects_an_active_user_without_touching_the_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='active@example.com', status=UserStatus.ACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'inactive' in response.json()['detail'].lower()
    assert provisioning.deleted == []
    assert client.get('/users', headers=HEADERS_ADMIN).json()['items'][0]['status'] == 'active'
    reset_config()


def test_permanent_delete_rejects_an_invited_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='invited@example.com', status=UserStatus.INVITED)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert provisioning.deleted == []
    reset_config()


def test_permanent_delete_rejects_self(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(USER, email='admin@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete(f'/users/{USER}/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'own account' in response.json()['detail']
    assert provisioning.deleted == []
    reset_config()


def test_permanent_delete_rejects_self_by_identity_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Production principals carry the Cognito subject, while the row keeps its
    # own id; matching only the row id would let an admin delete themselves.
    user = _make_user(
        'row-1',
        email='admin@example.com',
        status=UserStatus.INACTIVE,
        identity_id=USER,
    )
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/row-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'own account' in response.json()['detail']
    assert provisioning.deleted == []
    reset_config()


def test_permanent_delete_is_company_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    other = _make_user(
        OTHER_USER,
        company_id=OTHER_COMPANY,
        email='other@example.com',
        status=UserStatus.INACTIVE,
    )
    repo = _FakeUserRepository([other])
    provisioning = _FakeUserProvisioning()
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete(f'/users/{OTHER_USER}/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    assert provisioning.deleted == []
    assert len(repo._users) == 1
    reset_config()


def test_permanent_delete_nonexistent_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.delete('/users/nonexistent/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    reset_config()


def test_permanent_delete_provider_failure_keeps_the_row_and_is_not_leaked(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    user = _make_user('user-1', email='former@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(
        delete_failure=CognitoError('provider detail that must not leak')
    )
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 502
    assert 'provider detail' not in response.text
    assert 'provider detail' not in caplog.text
    # The address stays rowed because its provider account still exists.
    assert len(repo._users) == 1
    reset_config()


def test_permanent_delete_when_the_provider_account_is_already_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='former@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    provisioning = _FakeUserProvisioning(delete_result=False)
    client = _client(monkeypatch, repo, provisioning=provisioning)

    response = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert repo._users == {}
    reset_config()


def test_permanent_delete_audit_failure_does_not_undo_the_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user('user-1', email='former@example.com', status=UserStatus.INACTIVE)
    repo = _FakeUserRepository([user])
    client = _client(monkeypatch, repo, audit_log=_FakeAuditLog(fail=True))

    response = client.delete('/users/user-1/permanent', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert repo._users == {}
    reset_config()


def test_non_admin_forbidden(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    # Test each non-admin role
    for headers in [HEADERS_EXECUTIVE, HEADERS_FINANCE, HEADERS_AUDIT]:
        response = client.get('/users', headers=headers)
        assert response.status_code == 403, f'GET should be forbidden for {headers}'

        response = client.post(
            '/users',
            json={'email': 'test@example.com', 'role': 'executive_leadership'},
            headers=headers,
        )
        assert response.status_code == 403, f'POST should be forbidden for {headers}'

        response = client.patch('/users/user-1', json={'role': 'company_admin'}, headers=headers)
        assert response.status_code == 403, f'PATCH should be forbidden for {headers}'

        response = client.delete('/users/user-1', headers=headers)
        assert response.status_code == 403, f'DELETE should be forbidden for {headers}'

        response = client.post('/users/user-1/reset-mfa', headers=headers)
        assert response.status_code == 403, f'POST reset-mfa should be forbidden for {headers}'

        response = client.post('/users/user-1/resend-invite', headers=headers)
        assert response.status_code == 403, f'POST resend-invite should be forbidden for {headers}'

        response = client.delete('/users/user-1/permanent', headers=headers)
        assert response.status_code == 403, f'DELETE permanent should be forbidden for {headers}'

    reset_config()


def test_unauthorized_returns_403(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    # No headers
    response = client.get('/users')
    assert response.status_code == 403

    response = client.post(
        '/users', json={'email': 'test@example.com', 'role': 'executive_leadership'}
    )
    assert response.status_code == 403
    reset_config()


def test_published_openapi_schema_matches_contract(  # noqa: PLR0915
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    schema = create_app().openapi()

    # Check GET /users
    get_op = schema['paths']['/users']['get']
    assert get_op['operationId'] == 'list_users'
    assert '200' in get_op['responses']
    get_200 = get_op['responses']['200']['content']['application/json']['schema']
    assert get_200['$ref'] == '#/components/schemas/UserListResponse'

    # Check POST /users
    post_op = schema['paths']['/users']['post']
    assert post_op['operationId'] == 'invite_user'
    assert '201' in post_op['responses']
    assert '409' in post_op['responses']
    assert '422' in post_op['responses']
    assert '502' in post_op['responses']
    post_201 = post_op['responses']['201']['content']['application/json']['schema']
    assert post_201['$ref'] == '#/components/schemas/UserResponse'

    # Check PATCH /users/{user_id}
    patch_op = schema['paths']['/users/{user_id}']['patch']
    assert patch_op['operationId'] == 'update_user'
    assert '200' in patch_op['responses']
    assert '404' in patch_op['responses']
    assert '409' in patch_op['responses']

    # Check DELETE /users/{user_id}
    delete_op = schema['paths']['/users/{user_id}']['delete']
    assert delete_op['operationId'] == 'deactivate_user'
    assert '204' in delete_op['responses']
    assert '404' in delete_op['responses']
    assert '409' in delete_op['responses']

    # Check POST /users/{user_id}/reset-mfa
    reset_mfa_op = schema['paths']['/users/{user_id}/reset-mfa']['post']
    assert reset_mfa_op['operationId'] == 'reset_user_mfa'
    assert '200' in reset_mfa_op['responses']
    assert '404' in reset_mfa_op['responses']
    assert '409' in reset_mfa_op['responses']
    reset_mfa_200 = reset_mfa_op['responses']['200']['content']['application/json']['schema']
    assert reset_mfa_200['$ref'] == '#/components/schemas/MfaResetResponse'

    # Check POST /users/{user_id}/resend-invite
    resend_op = schema['paths']['/users/{user_id}/resend-invite']['post']
    assert resend_op['operationId'] == 'resend_user_invite'
    assert '204' in resend_op['responses']
    assert '404' in resend_op['responses']
    assert '409' in resend_op['responses']

    # Check DELETE /users/{user_id}/permanent
    permanent_op = schema['paths']['/users/{user_id}/permanent']['delete']
    assert permanent_op['operationId'] == 'permanently_delete_user'
    assert '204' in permanent_op['responses']
    assert '404' in permanent_op['responses']
    assert '409' in permanent_op['responses']
    assert '502' in permanent_op['responses']

    # Check schemas exist
    assert 'UserListResponse' in schema['components']['schemas']
    assert 'UserListItem' in schema['components']['schemas']
    assert 'InviteUserRequest' in schema['components']['schemas']
    assert 'UserResponse' in schema['components']['schemas']
    assert 'UpdateUserRequest' in schema['components']['schemas']
    assert 'MfaResetResponse' in schema['components']['schemas']

    reset_config()
