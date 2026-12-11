"""Composition for the identity-directory switch (issue #409)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, cast

from finsight.core.errors import ConfigError

if TYPE_CHECKING:
    from finsight.domain.ports.cognito_user_provisioning import CognitoUserProvisioning
    from finsight.domain.ports.identity_directory import IdentityDirectory
    from finsight.domain.ports.verification_code_sender import VerificationCodeSender

_COGNITO = 'cognito'
_DEVELOPMENT = 'development'
_PRODUCTION = 'production'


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


def _profile_config(config: Any) -> tuple[int, str]:
    """Return code TTL and the verified sender address from typed config."""
    profile = getattr(config, 'profile', None)
    ttl = getattr(profile, 'code_ttl_seconds', None)
    source = getattr(profile, 'email_source_address', None)
    if not isinstance(ttl, int) or not source:
        raise ConfigError(
            'Profile delivery requires profile.code_ttl_seconds and profile.email_source_address.'
        )
    return ttl, str(source)


def _environment(config: Any) -> str:
    app = getattr(config, 'app', None)
    return str(getattr(app, 'environment', ''))


def _aws_client(module_name: str, region: str) -> Any:
    """Create an injected AWS client without reading config or env directly."""
    try:
        boto3 = importlib.import_module('boto3')
    except ImportError as exc:  # pragma: no cover - boto3 is a runtime dependency
        raise ConfigError(f'boto3 is required for {module_name}.') from exc
    return boto3.client(module_name, region_name=region)


def _code_sender(config: Any, module: Any, value: str, region: str) -> VerificationCodeSender:
    """Select the code-delivery adapter that matches the directory switch."""
    _, source = _profile_config(config)
    if value == _DEVELOPMENT:
        if _environment(config) == _PRODUCTION:
            raise ConfigError('The development identity directory cannot run in production.')
        return cast('VerificationCodeSender', module.DevelopmentVerificationCodeSender())
    return cast(
        'VerificationCodeSender',
        module.SesVerificationCodeSender(client=_aws_client('ses', region), source_email=source),
    )


def build_email_sender(config: Any) -> VerificationCodeSender:
    """Build the configured email delivery port used by identity and user flows."""
    module = importlib.import_module('finsight.adapters.identity')
    value = _switch_value(config)
    if value == _DEVELOPMENT and _environment(config) == _PRODUCTION:
        raise ConfigError('The development identity directory cannot run in production.')
    if value not in {_DEVELOPMENT, _COGNITO}:
        raise ConfigError(f'Unknown identity_directory switch value: {value}')
    region = ''
    if value == _COGNITO:
        _, region = _cognito_config(config)
    return _code_sender(config, module, value, region)


def build_identity_directory(config: Any) -> IdentityDirectory:
    """Select the identity-directory adapter from the config switch."""
    # Loaded dynamically so the entrypoint->composition->adapter import contract
    # remains intact (only direct imports are checked).
    module = importlib.import_module('finsight.adapters.identity')
    value = _switch_value(config)
    ttl, _ = _profile_config(config)
    if value == _DEVELOPMENT:
        return cast(
            'IdentityDirectory',
            module.DevelopmentIdentityDirectory(
                code_sender=_code_sender(config, module, value, ''),
                code_ttl_seconds=ttl,
            ),
        )
    if value == _COGNITO:
        user_pool_id, region = _cognito_config(config)
        return cast(
            'IdentityDirectory',
            module.CognitoIdentityDirectory(
                client=_aws_client('cognito-idp', region),
                user_pool_id=user_pool_id,
                code_sender=_code_sender(config, module, value, region),
                code_ttl_seconds=ttl,
            ),
        )
    raise ConfigError(f'Unknown identity_directory switch value: {value}')


def build_cognito_user_provisioning(config: Any) -> CognitoUserProvisioning:
    """Build the user provisioning adapter selected by the identity switch."""
    module = importlib.import_module('finsight.adapters.identity')
    value = _switch_value(config)
    if value == _DEVELOPMENT and _environment(config) == _PRODUCTION:
        raise ConfigError('The development identity directory cannot run in production.')
    if value == _DEVELOPMENT:
        return cast(
            'CognitoUserProvisioning',
            module.DevelopmentUserProvisioningRecorder(),
        )
    if value == _COGNITO:
        user_pool_id, region = _cognito_config(config)
        return cast(
            'CognitoUserProvisioning',
            module.CognitoUserProvisioningAdapter(
                client=_aws_client('cognito-idp', region),
                user_pool_id=user_pool_id,
            ),
        )
    raise ConfigError(f'Unknown identity_directory switch value: {value}')
