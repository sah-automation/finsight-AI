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
from finsight.core.errors import EmailDeliveryError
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


def _client(
    monkeypatch: pytest.MonkeyPatch,
    repository: _FakeUserRepository,
    sender: _FakeEmailSender | None = None,
) -> TestClient:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    container = SimpleNamespace(
        user_repository=repository, verification_code_sender=sender or _FakeEmailSender()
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
) -> User:
    return User(
        id=user_id,
        company_id=company_id,
        email=email,
        role=Role(role),
        mfa_status=mfa_status,
        status=status,
        name=name,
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
    client = _client(monkeypatch, repo)

    response = client.post(
        '/users',
        json={'email': 'existing@example.com', 'role': 'executive_leadership'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 409
    body = response.json()
    assert 'already exists' in body['detail']
    reset_config()


def test_invite_user_invalid_role_returns_422(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.post(
        '/users',
        json={'email': 'newuser@example.com', 'role': 'invalid_role'},
        headers=HEADERS_ADMIN,
    )

    assert response.status_code == 422
    body = response.json()
    assert 'Invalid role' in body['detail']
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


def test_deactivate_nonexistent_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _FakeUserRepository())

    response = client.delete('/users/nonexistent', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    body = response.json()
    assert 'not found' in body['detail'].lower()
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


def test_resend_invite_delivers_a_fresh_invitation(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(
        'user-1',
        email='invited@example.com',
        role='executive_leadership',
        status=UserStatus.INVITED,
    )
    repo = _FakeUserRepository([user])
    sender = _FakeEmailSender()
    client = _client(monkeypatch, repo, sender)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 204
    assert sender.invitations == ['invited@example.com']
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
    client = _client(monkeypatch, repo, sender)

    denied = client.post(f'/users/{OTHER_USER}/resend-invite', headers=HEADERS_ADMIN)
    assert denied.status_code == 404
    assert sender.invitations == []

    allowed = client.post(f'/users/{OTHER_USER}/resend-invite', headers=HEADERS_OTHER_ADMIN)
    assert allowed.status_code == 204
    assert sender.invitations == ['other@example.com']
    reset_config()


def test_resend_invite_returns_409_for_active_user_without_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = _make_user(
        'user-1', email='active@example.com', role='executive_leadership', status=UserStatus.ACTIVE
    )
    sender = _FakeEmailSender()
    client = _client(monkeypatch, _FakeUserRepository([user]), sender)

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 409
    assert 'invited status' in response.json()['detail']
    assert sender.invitations == []
    reset_config()


def test_resend_invite_nonexistent_returns_404_without_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sender = _FakeEmailSender()
    client = _client(monkeypatch, _FakeUserRepository(), sender)

    response = client.post('/users/nonexistent/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 404
    assert sender.invitations == []
    reset_config()


def test_resend_invite_delivery_failure_is_not_leaked(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user('user-1', email='invited.example.com', status=UserStatus.INVITED)
    client = _client(monkeypatch, _FakeUserRepository([user]), _FakeEmailSender(fail=True))

    response = client.post('/users/user-1/resend-invite', headers=HEADERS_ADMIN)

    assert response.status_code == 502
    assert 'provider detail' not in response.text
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


def test_published_openapi_schema_matches_contract(monkeypatch: pytest.MonkeyPatch) -> None:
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

    # Check schemas exist
    assert 'UserListResponse' in schema['components']['schemas']
    assert 'UserListItem' in schema['components']['schemas']
    assert 'InviteUserRequest' in schema['components']['schemas']
    assert 'UserResponse' in schema['components']['schemas']
    assert 'UpdateUserRequest' in schema['components']['schemas']
    assert 'MfaResetResponse' in schema['components']['schemas']

    reset_config()
