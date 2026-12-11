"""Switch tests for identity_directory (issue #409)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import boto3  # type: ignore[import-untyped]
import pytest

from finsight.adapters.identity import (
    CognitoIdentityDirectory,
    CognitoUserProvisioningAdapter,
    DevelopmentIdentityDirectory,
    DevelopmentUserProvisioningRecorder,
    DevelopmentVerificationCodeSender,
    SesVerificationCodeSender,
)
from finsight.composition.identity_directory import (
    build_cognito_user_provisioning,
    build_identity_directory,
)
from finsight.core.errors import ConfigError


def _config(value: Any, *, environment: str = 'development') -> SimpleNamespace:
    return SimpleNamespace(
        switches=SimpleNamespace(identity_directory=value),
        auth=SimpleNamespace(user_pool_id='pool-1', region='us-east-1'),
        profile=SimpleNamespace(code_ttl_seconds=600, email_source_address='noreply@example.com'),
        app=SimpleNamespace(environment=environment),
    )


@pytest.mark.switch
def test_identity_directory_development_on() -> None:
    directory = build_identity_directory(_config('development'))

    assert isinstance(directory, DevelopmentIdentityDirectory)
    assert isinstance(directory._code_sender, DevelopmentVerificationCodeSender)


@pytest.mark.switch
def test_identity_directory_cognito_on(monkeypatch: pytest.MonkeyPatch) -> None:
    clients: list[str] = []

    def fake_client(name: str, **_kwargs: Any) -> object:
        clients.append(name)
        return object()

    monkeypatch.setattr(boto3, 'client', fake_client)

    directory = build_identity_directory(_config('cognito'))

    assert isinstance(directory, CognitoIdentityDirectory)
    assert isinstance(directory._code_sender, SesVerificationCodeSender)
    assert clients == ['cognito-idp', 'ses']


@pytest.mark.switch
def test_identity_directory_invalid_off() -> None:
    with pytest.raises(ConfigError, match='Unknown identity_directory switch value'):
        build_identity_directory(_config('unknown'))


@pytest.mark.switch
def test_development_directory_never_runs_in_production() -> None:
    with pytest.raises(ConfigError, match='cannot run in production'):
        build_identity_directory(_config('development', environment='production'))


@pytest.mark.switch
def test_missing_profile_config_fails_loudly() -> None:
    config = _config('development')
    config.profile = None

    with pytest.raises(ConfigError, match='Profile delivery requires'):
        build_identity_directory(config)


@pytest.mark.switch
def test_user_provisioning_development_selects_in_memory_recorder() -> None:
    provisioning = build_cognito_user_provisioning(_config('development'))

    assert isinstance(provisioning, DevelopmentUserProvisioningRecorder)


@pytest.mark.switch
def test_user_provisioning_cognito_selects_admin_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    clients: list[str] = []

    def fake_client(name: str, **_kwargs: Any) -> object:
        clients.append(name)
        return object()

    monkeypatch.setattr(boto3, 'client', fake_client)

    provisioning = build_cognito_user_provisioning(_config('cognito'))

    assert isinstance(provisioning, CognitoUserProvisioningAdapter)
    assert clients == ['cognito-idp']


@pytest.mark.switch
def test_user_provisioning_invalid_switch_fails_loudly() -> None:
    with pytest.raises(ConfigError, match='Unknown identity_directory switch value'):
        build_cognito_user_provisioning(_config('unknown'))


@pytest.mark.switch
def test_development_user_provisioning_never_runs_in_production() -> None:
    with pytest.raises(ConfigError, match='cannot run in production'):
        build_cognito_user_provisioning(_config('development', environment='production'))
