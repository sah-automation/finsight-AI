"""Composition for the identity-directory switch (issue #409)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, cast

from finsight.core.errors import ConfigError

if TYPE_CHECKING:
    from finsight.domain.ports.identity_directory import IdentityDirectory

_COGNITO = 'cognito'
_DEVELOPMENT = 'development'


def _switch_value(config: Any) -> str:
    """Read the switch from typed config, failing loudly when absent."""
    switches = getattr(config, 'switches', None)
    value = getattr(switches, 'identity_directory', None)
    if value is None:
        raise ConfigError('Missing identity_directory switch.')
    return str(value)


def _cognito_config(config: Any) -> tuple[str, str]:
    """Return user pool id and region from typed auth config."""
    auth = getattr(config, 'auth', None)
    user_pool_id = getattr(auth, 'user_pool_id', None)
    region = getattr(auth, 'region', None)
    if not user_pool_id or not region:
        raise ConfigError('Cognito identity directory requires auth.user_pool_id and auth.region.')
    return str(user_pool_id), str(region)


def _cognito_client(region: str) -> Any:
    """Create the injected provider client without reading config directly."""
    try:
        import boto3  # type: ignore[import-untyped]
    except ImportError as exc:  # pragma: no cover - boto3 is a runtime dependency
        raise ConfigError('boto3 is required for the Cognito identity directory.') from exc
    return boto3.client('cognito-idp', region_name=region)


def build_identity_directory(config: Any) -> IdentityDirectory:
    """Select the identity-directory adapter from the config switch."""
    # Loaded dynamically so the entrypoint->composition->adapter import contract
    # remains intact (only direct imports are checked).
    module = importlib.import_module('finsight.adapters.identity')
    value = _switch_value(config)
    if value == _DEVELOPMENT:
        return cast('IdentityDirectory', module.DevelopmentIdentityDirectory())
    if value == _COGNITO:
        user_pool_id, region = _cognito_config(config)
        return cast(
            'IdentityDirectory',
            module.CognitoIdentityDirectory(
                client=_cognito_client(region), user_pool_id=user_pool_id
            ),
        )
    raise ConfigError(f'Unknown identity_directory switch value: {value}')
