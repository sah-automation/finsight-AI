"""Contract tests for the development in-memory provisioning recorder."""

from __future__ import annotations

import asyncio

from finsight.adapters.identity.development_user_provisioning_recorder import (
    DevelopmentUserProvisioningRecorder,
)


def test_delete_user_removes_the_in_memory_provider_account() -> None:
    recorder = DevelopmentUserProvisioningRecorder()

    asyncio.run(recorder.create_user('gone@example.com', 'company-1'))

    assert asyncio.run(recorder.delete_user('gone@example.com', 'company-1')) is True
    assert asyncio.run(recorder.lookup_subject('gone@example.com')) is None


def test_delete_user_is_idempotent_for_an_unknown_account() -> None:
    recorder = DevelopmentUserProvisioningRecorder()

    assert asyncio.run(recorder.delete_user('missing@example.com', 'company-1')) is False


def test_disable_and_enable_change_the_recorded_state() -> None:
    recorder = DevelopmentUserProvisioningRecorder()
    asyncio.run(recorder.create_user('user@example.com', 'company-1'))

    assert asyncio.run(recorder.disable_user('user@example.com', 'company-1')) is True
    assert recorder.disabled == ['user@example.com']

    assert asyncio.run(recorder.enable_user('user@example.com', 'company-1')) is True
    assert recorder.enabled == ['user@example.com']


def test_disable_and_enable_are_idempotent_for_an_unknown_account() -> None:
    recorder = DevelopmentUserProvisioningRecorder()

    assert asyncio.run(recorder.disable_user('missing@example.com', 'company-1')) is False
    assert asyncio.run(recorder.enable_user('missing@example.com', 'company-1')) is False


def test_update_role_records_the_new_role_and_managed_groups() -> None:
    recorder = DevelopmentUserProvisioningRecorder()
    asyncio.run(recorder.create_user('user@example.com', 'company-1', role='company_admin'))

    updated = asyncio.run(
        recorder.update_role(
            'user@example.com',
            'company-1',
            'audit_compliance',
            managed_roles=('company_admin', 'audit_compliance'),
        )
    )

    assert updated is True
    assert recorder.role_updates == [
        {
            'email': 'user@example.com',
            'role': 'audit_compliance',
            'managed_roles': ('company_admin', 'audit_compliance'),
        }
    ]


def test_update_role_reports_a_missing_account() -> None:
    recorder = DevelopmentUserProvisioningRecorder()

    assert (
        asyncio.run(
            recorder.update_role(
                'missing@example.com',
                'company-1',
                'audit_compliance',
                managed_roles=('audit_compliance',),
            )
        )
        is False
    )
