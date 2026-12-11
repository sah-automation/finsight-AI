"""Unit tests for the shared API action permission dependency."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from finsight.core.config import reset_config
from finsight.entrypoints.api import effective_identity
from finsight.entrypoints.api.action_permission import ActionPermission, _scope_from_request

pytestmark = pytest.mark.unit


def test_scope_alias_from_asgi_scope_is_honored() -> None:
    request = SimpleNamespace(state=SimpleNamespace(), scope={'scope': ['invoice']})

    assert _scope_from_request(request) == ('invoice',)


def test_nested_access_scope_is_honored() -> None:
    request = SimpleNamespace(
        state=SimpleNamespace(),
        scope={'context': {'accessScope': ['invoice']}},
    )

    assert _scope_from_request(request) == ('invoice',)


def test_invalid_scope_value_fails_closed() -> None:
    request = SimpleNamespace(state=SimpleNamespace(), scope={'access_scope': object()})

    assert _scope_from_request(request) == ()


def _claims_request(access_scope: Any) -> Request:
    claims = {
        'custom:company_id': 'claims-company',
        'sub': 'claims-user',
        'role': 'corporate_finance_planners',
        'custom:access_scope': access_scope,
    }
    return Request(
        {
            'type': 'http',
            'headers': [],
            'aws.event': {'requestContext': {'authorizer': {'claims': claims}}},
        }
    )


@pytest.mark.parametrize(
    ('claim_value', 'expected'),
    [
        ('invoice', ('invoice',)),
        ('["invoice"]', ('invoice',)),
        ('invoice, board_report', ('invoice', 'board_report')),
    ],
)
def test_authenticated_claim_scope_is_honored(
    monkeypatch: pytest.MonkeyPatch,
    claim_value: Any,
    expected: tuple[str, ...],
) -> None:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()

    principal = asyncio.run(ActionPermission('kpi_view')(_claims_request(claim_value)))

    assert principal.access_scope == expected
    reset_config()


class _FakeUserRepository:
    """Returns one linked row for any verified identity."""

    def __init__(self, user: Any | None) -> None:
        self.user = user
        self.calls: list[str] = []

    async def resolve_identity(self, identity_id: str) -> Any | None:
        self.calls.append(identity_id)
        return self.user


def _role_claims_request(role: str) -> Request:
    claims = {
        'custom:company_id': 'claims-company',
        'sub': 'claims-user',
        'cognito:groups': [role],
    }
    return Request(
        {
            'type': 'http',
            'headers': [],
            'aws.event': {'requestContext': {'authorizer': {'claims': claims}}},
        }
    )


def _link_row(monkeypatch: pytest.MonkeyPatch, **overrides: Any) -> _FakeUserRepository:
    monkeypatch.setenv('ENVIRONMENT', 'test')
    reset_config()
    values: dict[str, Any] = {'role': 'company_admin', 'status': 'active'}
    values.update(overrides)
    repo = _FakeUserRepository(SimpleNamespace(**values))
    monkeypatch.setattr(
        effective_identity.container_mod,
        'get_container',
        lambda: SimpleNamespace(user_repository=repo),
    )
    return repo


def test_linked_row_role_grants_access_before_the_token_refreshes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A promoted user does not wait for the next access token to be allowed."""
    _link_row(monkeypatch, role='company_admin')

    principal = asyncio.run(
        ActionPermission('manage_users')(_role_claims_request('audit_compliance'))
    )

    assert principal.role_id == 'company_admin'
    reset_config()


def test_linked_row_role_revokes_access_before_the_token_refreshes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A demoted user loses the action even while the token still names it."""
    _link_row(monkeypatch, role='audit_compliance')

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(ActionPermission('manage_users')(_role_claims_request('company_admin')))

    assert exc_info.value.status_code == 403
    reset_config()


def test_inactive_linked_row_is_refused_before_the_token_expires(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deactivation takes effect on an already-issued token, not only at sign-in."""
    _link_row(monkeypatch, role='company_admin', status='inactive')

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(ActionPermission('manage_users')(_role_claims_request('company_admin')))

    assert exc_info.value.status_code == 403
    assert 'not active' in str(exc_info.value.detail).lower()
    reset_config()
