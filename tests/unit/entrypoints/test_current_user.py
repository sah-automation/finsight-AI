"""Unit tests for the current-user entrypoint."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import TYPE_CHECKING

from finsight.entrypoints.api import _current_user_profile
from finsight.entrypoints.api.current_user import CurrentUser, _handle

if TYPE_CHECKING:
    import pytest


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
