"""HTTP contract tests for the current-user endpoint (issue #465).

These tests drive the HTTP surface: a FastAPI app wired with the authentication
middleware, routing, the shared handler, the first-sign-in bootstrap and the
permissions config. They deliberately do not call the shared handler directly,
because that is what hid the wiring defect: a hand-built context that no real
request produced.

Verified token claims and middleware-resolved request state are authoritative.
Client-supplied ``x-company-id`` / ``x-user-id`` / ``x-role`` headers are only a
development fallback.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Literal

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

import finsight.composition.container as container_mod
from finsight.core.config import reset_config
from finsight.domain.entities.user import UserStatus
from finsight.entrypoints.api import _current_user_profile, auth_middleware, current_user
from finsight.entrypoints.api.app import create_app
from finsight.entrypoints.api.auth_middleware import AuthMiddleware
from finsight.entrypoints.api.correlation_middleware import CorrelationMiddleware

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
OTHER_COMPANY = '7e1a0000-0000-4000-8000-000000000002'
IDENTITY = 'sub-1'
EMAIL = 'admin@example.com'
NAME = 'Alex Admin'

CURRENT_USER_PATHS = (
    '/me',
    '/me/',
    '/current-user',
    '/current-user/',
    '/current_user',
    '/current_user/',
    '/users/me',
    '/user',
    '/user/',
    '/user/me',
    '/auth',
    '/auth/',
    '/auth/me',
    '/whoami',
    '/whoami/',
)

BEARER = {'Authorization': 'Bearer test-access-token'}

TokenVerification = Literal['none', 'cognito_jwt']


class _FakeAuditLog:
    """Records the audit entries raised while resolving the current user."""

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    async def append(self, company_id: Any = None, **kwargs: Any) -> None:
        self.entries.append({'company_id': company_id, **kwargs})


class _FakeUserRepository:
    """Minimal fake of the identity-link lookups the bootstrap needs."""

    def __init__(self, user: Any | None = None) -> None:
        self.user = user
        self.resolve_calls: list[str] = []
        self.status_updates: list[tuple[str, Any]] = []

    async def update_user(
        self,
        company_id: Any,
        user_id: Any,
        email: Any = None,
        role: Any = None,
        status: Any = None,
    ) -> Any | None:
        if self.user is None:
            return None
        self.status_updates.append((str(user_id), status))
        self.user.status = status
        return self.user

    async def resolve_identity(self, identity_id: str) -> Any | None:
        self.resolve_calls.append(identity_id)
        if self.user is None:
            return None
        if getattr(self.user, 'identity_id', None) != identity_id:
            return None
        return self.user

    async def get_user_by_identity_id(self, company_id: Any, identity_id: str) -> Any | None:
        if self.user is None:
            return None
        if str(self.user.company_id) != str(company_id):
            return None
        if getattr(self.user, 'identity_id', None) != identity_id:
            return None
        return self.user

    async def get_user_by_email(self, company_id: Any, email: str) -> Any | None:
        return None

    async def get_user(self, company_id: Any, user_id: Any) -> Any | None:
        return None


class _RecordingTracer:
    """Tracing double recording the emitted request spans."""

    def __init__(self) -> None:
        self.spans: list[dict[str, Any]] = []

    async def start_span(
        self,
        company_id: Any,
        operation: str | None = None,
        *,
        trace_id: Any = None,
        attributes: dict[str, Any] | None = None,
        **_kwargs: Any,
    ) -> object:
        self.spans.append(
            {
                'company_id': company_id,
                'operation': operation,
                'attributes': dict(attributes or {}),
            }
        )
        return object()


def _linked_user(**overrides: Any) -> SimpleNamespace:
    user = SimpleNamespace(
        id='user-1',
        company_id=COMPANY,
        email=EMAIL,
        role='company_admin',
        name=NAME,
        identity_id=IDENTITY,
        photo_key=None,
    )
    for key, value in overrides.items():
        setattr(user, key, value)
    return user


def _config(*, token_verification: TokenVerification) -> SimpleNamespace:
    return SimpleNamespace(
        switches=SimpleNamespace(token_verification=token_verification),
        auth=SimpleNamespace(),
    )


class _FakeCompanyRepository:
    """Minimal company lookup used to resolve the display name."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[str] = []

    async def get_company(self, company_id: Any) -> Any:
        self.calls.append(str(company_id))
        return SimpleNamespace(name=self.name)


def _client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    repository: _FakeUserRepository | None = None,
    company_repository: Any | None = None,
    token_verification: TokenVerification = 'cognito_jwt',  # noqa: S107 - switch value, not a secret
    claims: dict[str, Any] | None = None,
    tracer: _RecordingTracer | None = None,
    audit_log: _FakeAuditLog | None = None,
) -> TestClient:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    repo = repository if repository is not None else _FakeUserRepository()
    container = SimpleNamespace(
        user_repository=repo,
        identity_directory=None,
        company_repository=company_repository,
        audit_log=audit_log or _FakeAuditLog(),
    )
    monkeypatch.setattr(container_mod, 'get_container', lambda: container)
    monkeypatch.setattr(_current_user_profile, 'get_container', lambda: container)

    monkeypatch.setattr(
        auth_middleware, 'get_config', lambda: _config(token_verification=token_verification)
    )
    if claims is not None:
        monkeypatch.setattr(
            auth_middleware,
            'verify_cognito_access_token',
            lambda _token, *, auth: dict(claims),  # noqa: ARG005 - fake signature
        )

    app = FastAPI()
    app.add_middleware(CorrelationMiddleware, tracing=tracer)
    app.add_middleware(AuthMiddleware)
    app.include_router(current_user.router)
    for extra in current_user.EXTRA_ROUTERS:
        app.include_router(extra)
    return TestClient(app)


def _verified_claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        'sub': IDENTITY,
        'cognito:groups': ['company_admin'],
        'token_use': 'access',
    }
    claims.update(overrides)
    return claims


def test_first_signin_bootstraps_company_from_verified_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A verified subject with a role group but no Company claim signs in."""
    repo = _FakeUserRepository(_linked_user())
    client = _client(monkeypatch, repository=repo, claims=_verified_claims())

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['company_id'] == COMPANY
    assert body['company_name'] == COMPANY
    assert body['role'] == 'company_admin'
    assert body['role_id'] == 'company_admin'
    assert body['user_id'] == IDENTITY
    assert 'manage_users' in body['permissions']
    assert 'manage_users' in body['role_actions']
    assert body['category_permissions'] == {}
    assert repo.resolve_calls == [IDENTITY]


def test_first_signin_promotes_an_invited_user_to_active_and_audits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Accepting the provider invitation activates the row on first resolution."""
    repo = _FakeUserRepository(_linked_user(status=UserStatus.INVITED))
    audit_log = _FakeAuditLog()
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(),
        audit_log=audit_log,
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    assert repo.status_updates == [('user-1', UserStatus.ACTIVE)]
    assert len(audit_log.entries) == 1
    entry = audit_log.entries[0]
    assert entry['company_id'] == COMPANY
    assert entry['action'] == 'user.activated'
    assert entry['resource_type'] == 'user'
    assert entry['resource_id'] == 'user-1'
    assert entry['detail_display_text'] == 'Invitation accepted.'
    assert EMAIL not in repr(entry)


def test_first_signin_leaves_an_active_user_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository(_linked_user(status=UserStatus.ACTIVE))
    audit_log = _FakeAuditLog()
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(),
        audit_log=audit_log,
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    assert repo.status_updates == []
    assert audit_log.entries == []


def test_company_display_name_resolves_from_the_company_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sidebar shows the company name, never the raw company id."""
    repo = _FakeUserRepository(_linked_user())
    companies = _FakeCompanyRepository('SAH Creatives')
    client = _client(
        monkeypatch,
        repository=repo,
        company_repository=companies,
        claims=_verified_claims(),
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['company_id'] == COMPANY
    assert body['company_name'] == 'SAH Creatives'
    assert body['company_display_name'] == 'SAH Creatives'
    assert companies.calls == [COMPANY]


def test_every_role_bootstraps_the_same_way(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Session bootstrap does not depend on the caller's Role."""
    repo = _FakeUserRepository(_linked_user(role='audit_compliance'))
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(**{'cognito:groups': ['audit_compliance']}),
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['company_id'] == COMPANY
    assert body['role'] == 'audit_compliance'
    assert body['category_permissions']['invoice'] == ['read', 'view_original']


def test_bootstrap_supplies_name_and_email_when_directory_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository(_linked_user())
    client = _client(monkeypatch, repository=repo, claims=_verified_claims())

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['name'] == NAME
    assert body['email'] == EMAIL


def test_unlinked_verified_identity_is_rejected_with_company_context_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository(user=None)
    client = _client(monkeypatch, repository=repo, claims=_verified_claims())

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 403
    assert response.json()['detail'] == 'Authenticated company context is required.'


def test_verified_company_claim_wins_over_forged_company_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(**{'custom:company_id': COMPANY}),
    )

    response = client.get(
        '/me',
        headers={**BEARER, 'x-company-id': OTHER_COMPANY, 'x-role': 'audit_compliance'},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['company_id'] == COMPANY
    assert body['role'] == 'company_admin'


def test_verified_role_claim_wins_over_forged_role_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A forged role header cannot upgrade permissions past the verified group."""
    repo = _FakeUserRepository(_linked_user(role='audit_compliance'))
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(
            **{'cognito:groups': ['audit_compliance'], 'custom:company_id': COMPANY}
        ),
    )

    response = client.get('/me', headers={**BEARER, 'x-role': 'company_admin'})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['role'] == 'audit_compliance'
    assert 'manage_users' not in body['permissions']


def test_linked_row_role_wins_over_a_stale_token_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Company Admin role change applies on the next request, not at refresh."""
    repo = _FakeUserRepository(_linked_user(role='audit_compliance'))
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(
            **{'cognito:groups': ['company_admin'], 'custom:company_id': COMPANY}
        ),
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['role'] == 'audit_compliance'
    assert body['role_id'] == 'audit_compliance'
    assert 'manage_users' not in body['permissions']


def test_inactive_linked_row_is_refused_even_with_a_valid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deactivation ends an already-issued session, not only new sign-ins."""
    repo = _FakeUserRepository(_linked_user(status=UserStatus.INACTIVE))
    client = _client(monkeypatch, repository=repo, claims=_verified_claims())

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 403
    assert 'not active' in response.json()['detail'].lower()


def test_missing_role_context_is_rejected_with_the_role_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository(_linked_user(role=None))
    client = _client(
        monkeypatch,
        repository=repo,
        claims={'sub': IDENTITY, 'custom:company_id': COMPANY, 'token_use': 'access'},
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 403
    assert response.json()['detail'] == 'Authenticated role context is required.'


def test_unknown_verified_role_is_rejected_with_the_unknown_role_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    client = _client(
        monkeypatch,
        repository=repo,
        claims=_verified_claims(**{'custom:company_id': COMPANY, 'cognito:groups': ['ghost_role']}),
    )

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 403
    assert response.json()['detail'] == 'Unknown or unauthorized role.'


def test_header_identity_still_resolves_when_token_verification_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository()
    client = _client(monkeypatch, repository=repo, token_verification='none')

    response = client.get(
        '/me',
        headers={
            'x-company-id': COMPANY,
            'x-user-id': IDENTITY,
            'x-role': 'company_admin',
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['company_id'] == COMPANY
    assert body['user_id'] == IDENTITY
    assert body['role'] == 'company_admin'


def test_every_current_user_alias_behaves_identically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _FakeUserRepository(_linked_user())
    client = _client(monkeypatch, repository=repo, claims=_verified_claims())

    bodies = {}
    for path in CURRENT_USER_PATHS:
        response = client.get(path, headers=BEARER)
        assert response.status_code == 200, f'{path}: {response.text}'
        bodies[path] = response.json()

    baseline = bodies['/me']
    for path, body in bodies.items():
        assert body == baseline, path


def test_rejected_identity_is_visible_on_the_request_span(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tracer = _RecordingTracer()
    repo = _FakeUserRepository(user=None)
    client = _client(monkeypatch, repository=repo, claims=_verified_claims(), tracer=tracer)

    response = client.get('/me', headers=BEARER)

    assert response.status_code == 403
    assert len(tracer.spans) == 1
    attributes = tracer.spans[0]['attributes']
    assert attributes['status_code'] == 403
    assert attributes['user_id'] == IDENTITY
    assert attributes['role'] == 'company_admin'


def test_openapi_contract_drops_the_context_query_parameter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    schema = create_app().openapi()

    current_user_operations = {
        path
        for path, operations in schema['paths'].items()
        for operation in operations.values()
        if isinstance(operation, dict)
        and str(operation.get('operationId', '')).startswith('current_user')
    }
    assert current_user_operations == set(CURRENT_USER_PATHS)

    for path in CURRENT_USER_PATHS:
        parameters = schema['paths'][path]['get'].get('parameters', [])
        assert 'context' not in {parameter['name'] for parameter in parameters}, path
