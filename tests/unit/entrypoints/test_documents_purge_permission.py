"""Permanent purge on the documents entrypoint is gated by ``document_purge``."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from finsight.core.config import reset_config
from finsight.entrypoints.api import documents

pytestmark = pytest.mark.unit

COMPANY_ID = '7e1a0000-0000-4000-8000-000000000001'


@pytest.fixture(autouse=True)
def _reload_permissions() -> None:
    reset_config()


def test_document_purge_role_action_allows_purge() -> None:
    assert documents._purge_allowed('corporate_finance_planners') is True


@pytest.mark.parametrize(
    'role',
    ['audit_compliance', 'executive_leadership', 'company_admin'],
)
def test_roles_without_document_purge_are_denied(role: str) -> None:
    assert documents._purge_allowed(role) is False


@pytest.mark.parametrize('role', [None, '', '   ', 'anonymous'])
def test_missing_role_fails_closed(role: object) -> None:
    assert documents._purge_allowed(role) is False


def test_role_candidates_are_normalised_before_the_check() -> None:
    candidate = SimpleNamespace(role='corporate_finance_planners')

    assert documents._purge_allowed(candidate) is True


def test_purge_action_is_refused_before_any_document_work() -> None:
    payload = {
        'action': 'purge',
        'company_id': COMPANY_ID,
        'role': 'audit_compliance',
    }

    with pytest.raises(documents._ForbiddenError):
        asyncio.run(documents._handle(payload=payload))


def test_purge_action_reaches_the_use_case_for_a_privileged_role() -> None:
    payload = {
        'action': 'purge',
        'company_id': COMPANY_ID,
        'role': 'corporate_finance_planners',
    }
    raised: Exception | None = None
    try:
        asyncio.run(documents._handle(payload=payload))
    except Exception as exc:  # noqa: BLE001
        raised = exc

    # Anything may happen downstream (no repository in a unit test), but the
    # permission gate itself must not be what stops the privileged role.
    assert not isinstance(raised, documents._ForbiddenError)
