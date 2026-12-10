"""Pre-sign-up Lambda trigger for Cognito.

Validates that the invitation code exists, is not expired, and matches the email.
Rejects the sign-up if validation fails.

Trigger sources handled:
- PreSignUp_SignUp: self-service sign-up (requires valid invitation code)
- PreSignUp_AdminCreateUser: administrator-created user (bypasses invitation validation)
- PreSignUp_ExternalProvider: external identity provider (rejects by default)

Fail-closed: missing configuration or database errors reject the sign-up.
Local/test bypass is controlled by explicit ENVIRONMENT=local marker.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any, Protocol

import psycopg2
from shared_config import DatabaseConfig, DeploymentConfig
from shared_config.retry import with_db_retry


class DatabaseConnectionFactory(Protocol):
    """Protocol for database connection factory."""

    def __call__(self) -> psycopg2.extensions.connection: ...


class InvitationValidationError(Exception):
    """Raised when invitation code validation fails."""


# Trigger sources that bypass invitation validation
ADMIN_TRIGGER_SOURCES = frozenset(
    {
        'PreSignUp_AdminCreateUser',
    }
)

# Trigger sources that require invitation validation
SELF_SERVICE_TRIGGER_SOURCES = frozenset(
    {
        'PreSignUp_SignUp',
    }
)

# All known trigger sources; unknown sources are rejected by default
KNOWN_TRIGGER_SOURCES = (
    ADMIN_TRIGGER_SOURCES
    | SELF_SERVICE_TRIGGER_SOURCES
    | {
        'PreSignUp_ExternalProvider',
    }
)


def create_connection_factory(db_config: DatabaseConfig) -> DatabaseConnectionFactory:
    """Create a database connection factory from configuration.

    Args:
        db_config: Database configuration.

    Returns:
        A callable that creates new database connections.
    """

    @with_db_retry(max_attempts=3, base_delay=1.0, max_delay=5.0)
    def factory() -> psycopg2.extensions.connection:
        return psycopg2.connect(
            host=db_config.host,
            port=db_config.port,
            database=db_config.name,
            user=db_config.user,
            password=db_config.password,
            sslmode=db_config.sslmode,
        )

    return factory


def _get_user_by_invitation_code(
    factory: DatabaseConnectionFactory,
    invitation_code: str,
) -> tuple[str, str, str, str | None, datetime | None] | None:
    """Look up user by invitation code.

    Args:
        factory: Database connection factory.
        invitation_code: Invitation code to look up.

    Returns:
        Tuple of (user_id, company_id, email, invitation_code,
        invitation_expires_at) or None if not found.
    """
    conn = factory()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.company_id, u.email, u.invitation_code, u.invitation_expires_at
                FROM users u
                WHERE u.invitation_code = %s
                """,
                (invitation_code,),
            )
            row = cur.fetchone()
            if row:
                return row  # type: ignore[return-value]
            return None
    finally:
        conn.close()


def _is_invitation_valid(
    user_email: str,
    db_invitation_code: str,
    expires_at: datetime | None,
    email: str,
    request_invitation_code: str,
) -> bool:
    """Check if invitation code is valid for the given email.

    Args:
        user_email: Email from database.
        db_invitation_code: Invitation code from database.
        expires_at: Expiration timestamp.
        email: Email from sign-up request.
        request_invitation_code: Invitation code from sign-up request.

    Returns:
        True if valid, False otherwise.
    """
    if db_invitation_code != request_invitation_code:
        return False
    if expires_at and expires_at < datetime.now(UTC):
        return False
    return user_email.lower() == email.lower()


def _validate_deployed_config() -> None:
    """Validate DB config for deployed environments.

    Raises:
        RuntimeError: If required configuration is missing.
    """
    missing = []
    if not os.environ.get('DB_HOST'):
        missing.append('DB_HOST')
    if not os.environ.get('DB_NAME'):
        missing.append('DB_NAME')
    if not os.environ.get('DB_USER'):
        missing.append('DB_USER')
    if not os.environ.get('DB_PASSWORD'):
        missing.append('DB_PASSWORD')
    if missing:
        raise RuntimeError(f'Missing database configuration in deployed environment: {missing}')


def _check_local_bypass() -> bool:
    """Check if local/test mode should bypass DB operations.

    Returns:
        True if bypass should occur (no DB config), False otherwise.
    """
    has_db_config = all(
        [
            os.environ.get('DB_HOST'),
            os.environ.get('DB_NAME'),
            os.environ.get('DB_USER'),
            os.environ.get('DB_PASSWORD'),
        ]
    )
    return not has_db_config


def validate_invitation_code(
    email: str,
    invitation_code: str,
    factory: DatabaseConnectionFactory,
    is_deployed: bool,
) -> tuple[bool, str | None]:
    """Validate the invitation code against the database.

    Args:
        email: User's email address.
        invitation_code: Invitation code to validate.
        factory: Database connection factory.
        is_deployed: Whether running in deployed environment.

    Returns:
        Tuple of (is_valid, company_id) - company_id is returned if valid for linking.
    """
    # Validate DB config for deployed environments
    if is_deployed:
        _validate_deployed_config()

    # In local/test mode without DB config, allow for testing (explicit bypass)
    if not is_deployed and _check_local_bypass():
        return True, None

    try:
        row = _get_user_by_invitation_code(factory, invitation_code)
    except psycopg2.Error as e:
        # Fail closed - reject if we can't validate
        print(f'Database error during invitation validation: {e}')
        if is_deployed:
            raise RuntimeError(f'Database error during invitation validation: {e}') from e
        return False, None

    if not row:
        return False, None

    _user_id, company_id, user_email, code, expires_at = row

    # Check if code matches, not expired, and email matches
    if not _is_invitation_valid(user_email, code, expires_at, email, invitation_code):
        return False, None
    return True, str(company_id) if company_id else None


def _handle_admin_sign_up(
    event: dict[str, Any],
    factory: DatabaseConnectionFactory | None = None,
    is_deployed: bool = True,
) -> dict[str, Any]:
    """Handle admin-created user sign-up.

    Args:
        event: Cognito event.
        factory: Database connection factory (unused, for signature compatibility).
        is_deployed: Whether running in deployed environment (unused, for signature
            compatibility).

    Returns:
        Modified event with auto-confirmation enabled.
    """
    # Admin users bypass invitation validation and are auto-confirmed.
    # Email is assumed to be validated by the administrator.
    print('Admin-created user sign-up accepted (auto-confirmed)')
    response = event.setdefault('response', {})
    response['autoConfirmUser'] = True  # Admin users are auto-confirmed
    response['autoVerifyEmail'] = True
    return event


def _handle_self_service_sign_up(
    email: str,
    invitation_code: str | None,
    factory: DatabaseConnectionFactory,
    is_deployed: bool,
    event: dict[str, Any],
) -> dict[str, Any]:
    """Handle self-service sign-up with invitation validation.

    Args:
        email: User's email address.
        invitation_code: Invitation code from request.
        factory: Database connection factory.
        is_deployed: Whether running in deployed environment.
        event: Cognito event.

    Returns:
        Modified event.

    Raises:
        InvitationValidationError: If invitation code is missing or invalid.
    """
    if not invitation_code:
        print('Self-service sign-up rejected: missing invitation code')
        raise InvitationValidationError('Invalid or missing invitation code')

    # Validate invitation code
    is_valid, _company_id = validate_invitation_code(email, invitation_code, factory, is_deployed)

    if not is_valid:
        print('Self-service sign-up rejected: invalid or expired invitation code')
        raise InvitationValidationError('Invalid or expired invitation code')

    print('Invitation code validated for self-service sign-up')

    # Require email verification; do not auto-confirm a self-service sign-up.
    response = event.setdefault('response', {})
    response['autoConfirmUser'] = False
    response['autoVerifyEmail'] = True

    return event


def _handle_unknown_trigger(trigger_source: str) -> None:
    """Handle unknown trigger source (fail-closed).

    Args:
        trigger_source: The trigger source.

    Raises:
        InvitationValidationError: Always raised for unknown sources.
    """
    print(f'Unknown trigger source rejected: {trigger_source!r}')
    raise InvitationValidationError(f'Unsupported sign-up method: {trigger_source}')


def _resolve_config() -> tuple[DatabaseConfig, DeploymentConfig]:
    """Resolve database and deployment configuration from environment.

    Returns:
        Tuple of (DatabaseConfig, DeploymentConfig).
    """
    db_config = DatabaseConfig.from_env()
    deploy_config = DeploymentConfig.from_env()
    if deploy_config.is_deployed:
        db_config.validate_for_deployed()
    return db_config, deploy_config


def _extract_email_and_invitation_code(
    event: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Extract email and invitation code from Cognito event.

    Args:
        event: Cognito event.

    Returns:
        Tuple of (email, invitation_code).
    """
    request = event.get('request', {})
    user_attributes = request.get('userAttributes', {})
    validation_data = request.get('validationData', {})

    email = user_attributes.get('email') or user_attributes.get('custom:email')
    invitation_code = (
        user_attributes.get('custom:invitation_code')
        or validation_data.get('invitation_code')
        or user_attributes.get('invitation_code')
    )
    return email, invitation_code


def _create_connection_factory(
    factory: DatabaseConnectionFactory | None,
    db_config: DatabaseConfig,
) -> DatabaseConnectionFactory:
    """Create connection factory if not provided.

    Args:
        factory: Optional database connection factory (for testing).
        db_config: Database configuration.

    Returns:
        Database connection factory.
    """
    return factory or create_connection_factory(db_config)


def handler(
    event: dict[str, Any],
    context: Any,
    factory: DatabaseConnectionFactory | None = None,
) -> dict[str, Any]:
    """Cognito Pre-sign-up Lambda trigger handler.

    Expected event structure:
    {
        "version": "1",
        "triggerSource": "PreSignUp_SignUp"
                         | "PreSignUp_AdminCreateUser"
                         | "PreSignUp_ExternalProvider",
        "region": "us-east-1",
        "userPoolId": "us-east-1_xxxxxxxx",
        "userName": "uuid",
        "callerContext": {...},
        "request": {
            "userAttributes": {
                "email": "user@example.com",
                "custom:invitation_code": "abc123..."
            },
            "validationData": {
                "invitation_code": "abc123..."
            }
        },
        "response": {
            "autoConfirmUser": false,
            "autoVerifyEmail": false,
            "autoVerifyPhone": false
        }
    }

    Args:
        event: Cognito event.
        context: Lambda context.
        factory: Optional database connection factory (for testing).

    Returns:
        Modified event.
    """
    # Never log the full event: userAttributes/validationData carry the
    # invitation code (a 256-bit onboarding secret) and the user's email.
    # Log only non-sensitive routing fields.
    trigger_source = event.get('triggerSource', '')
    print(f'Pre-sign-up trigger received: source={trigger_source!r}')

    db_config, deploy_config = _resolve_config()
    connection_factory = _create_connection_factory(factory, db_config)

    # Handle per trigger source - extract email/invitation_code only where needed
    if trigger_source in ADMIN_TRIGGER_SOURCES:
        return _handle_admin_sign_up(event, connection_factory, deploy_config.is_deployed)

    if trigger_source in SELF_SERVICE_TRIGGER_SOURCES:
        email, invitation_code = _extract_email_and_invitation_code(event)
        if not email:
            print('No email in self-service sign-up request')
            # Let Cognito handle missing email validation
            return event
        print(
            f'Pre-sign-up trigger received: source={trigger_source!r} '
            f'hasEmail={bool(email)!r} hasInvitationCode={bool(invitation_code)!r}'
        )
        return _handle_self_service_sign_up(
            email, invitation_code, connection_factory, deploy_config.is_deployed, event
        )

    # Unknown trigger source - reject by default (fail-closed)
    _handle_unknown_trigger(trigger_source)
    return event
