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
