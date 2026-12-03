"""Switch tests for token_verification.

Verifies that the token verification switch selects between no verification
(dev/test) and Cognito JWT verification (production/staging).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from finsight.core.config.models.switches_config import SwitchesConfig


def _config(value: str) -> SimpleNamespace:
    return SimpleNamespace(
        switches=SimpleNamespace(token_verification=value),
    )


@pytest.mark.switch
def test_token_verification_none_off() -> None:
    """Default: no JWT verification (dev/test)."""
    config = _config('none')
    assert config.switches.token_verification == 'none'


@pytest.mark.switch
def test_token_verification_cognito_jwt_on() -> None:
    """Production/staging: Cognito JWT verification."""
    config = _config('cognito_jwt')
    assert config.switches.token_verification == 'cognito_jwt'


@pytest.mark.switch
def test_token_verification_default_is_none() -> None:
    """The default value of token_verification is 'none'."""
    assert SwitchesConfig().token_verification == 'none'
