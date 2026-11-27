"""Switch tests for identity_directory (issue #409)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import boto3  # type: ignore[import-untyped]
import pytest

from finsight.adapters.identity import (
    CognitoIdentityDirectory,
    DevelopmentIdentityDirectory,
)
from finsight.composition.identity_directory import build_identity_directory
from finsight.core.errors import ConfigError


def _config(value: Any) -> SimpleNamespace:
    return SimpleNamespace(
        switches=SimpleNamespace(identity_directory=value),
        auth=SimpleNamespace(user_pool_id='pool-1', region='us-east-1'),
    )


@pytest.mark.switch
def test_identity_directory_development_on() -> None:
    directory = build_identity_directory(_config('development'))

    assert isinstance(directory, DevelopmentIdentityDirectory)


@pytest.mark.switch
def test_identity_directory_cognito_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(boto3, 'client', lambda *_args, **_kwargs: object())

    directory = build_identity_directory(_config('cognito'))

    assert isinstance(directory, CognitoIdentityDirectory)


@pytest.mark.switch
def test_identity_directory_invalid_off() -> None:
    with pytest.raises(ConfigError, match='Unknown identity_directory switch value'):
        build_identity_directory(_config('unknown'))
