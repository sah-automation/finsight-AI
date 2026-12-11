"""Tests for the users API helpers that resolve ports from the container."""

from __future__ import annotations

from finsight.composition import build_container
from finsight.core.config.loader import load_config
from finsight.entrypoints.api.user_helpers import _get_user_provisioning


def test_get_user_provisioning_reads_the_composed_container() -> None:
    """Invite and resend flows must find the provider port in the real container."""
    container = build_container(config=load_config('test'))

    assert _get_user_provisioning() is container.cognito_user_provisioning
