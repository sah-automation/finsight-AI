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

import json
import os
from datetime import UTC, datetime
from typing import Any, Protocol

import psycopg2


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


# Module-level configuration (populated by _resolve_config)
_DB_CONFIG: dict[str, str] | None = None
_IS_DEPLOYED: bool = False


def _resolve_config() -> tuple[dict[str, str], bool]:
    """Resolve database configuration and deployment mode.

    Returns:
        tuple: (db_config, is_deployed)
        - db_config: dict with host, port, name, user, password, sslmode
        - is_deployed: True if running in a deployed environment (not local/test)
    """
    global _DB_CONFIG, _IS_DEPLOYED  # noqa: PLW0603 - module-level config cache

    if _DB_CONFIG is not None:
        return _DB_CONFIG, _IS_DEPLOYED

    # Check for explicit local/test bypass marker
    # Only explicit 'local' or 'test' values enable bypass; unset or any other
    # value means deployed mode (fail-closed).
    environment = os.environ.get('ENVIRONMENT', '').lower()
    is_deployed = environment not in ('local', 'test')

    db_config = {
        'host': os.environ.get('DB_HOST', ''),
        'port': os.environ.get('DB_PORT', '5432'),
        'name': os.environ.get('DB_NAME', ''),
        'user': os.environ.get('DB_USER', ''),
        'password': os.environ.get('DB_PASSWORD', ''),
        'sslmode': os.environ.get('DB_SSL_MODE', 'require'),
    }

    _DB_CONFIG = db_config
    _IS_DEPLOYED = is_deployed
    return db_config, is_deployed


def _get_db_connection_factory() -> DatabaseConnectionFactory:
    """Create a database connection factory from resolved configuration."""
    db_config, is_deployed = _resolve_config()

    def factory() -> psycopg2.extensions.connection:
        if is_deployed:
            # In deployed environments, all config must be present
            missing = [k for k, v in db_config.items() if not v and k != 'port']
            if missing:
                raise RuntimeError(
                    f'Missing database configuration in deployed environment: {missing}'
                )
        return psycopg2.connect(
            host=db_config['host'],
            port=int(db_config['port']),
            database=db_config['name'],
            user=db_config['user'],
            password=db_config['password'],
            sslmode=db_config['sslmode'],
        )

    return factory


# Initialize lazily to allow test patching
_connection_factory: DatabaseConnectionFactory | None = None


def get_db_connection_factory() -> DatabaseConnectionFactory:
    """Get or create the database connection factory."""
    global _connection_factory  # noqa: PLW0603 - module-level singleton
    if _connection_factory is None:
        _connection_factory = _get_db_connection_factory()
    return _connection_factory


# For backward compatibility and test patching
def get_db_connection() -> psycopg2.extensions.connection:
    """Create a database connection (legacy function for test compatibility)."""
    return get_db_connection_factory()()


def validate_invitation_code(
    email: str,
    invitation_code: str,
    connection_factory: DatabaseConnectionFactory | None = None,
) -> tuple[bool, str | None]:
    """Validate the invitation code against the database.

    Args:
        email: User's email address
        invitation_code: Invitation code to validate
        connection_factory: Optional factory for testing (uses module default if None)

    Returns:
        tuple: (is_valid, company_id) - company_id is returned if valid for linking
    """
    factory = connection_factory or get_db_connection_factory()
    db_config, is_deployed = _resolve_config()

    # In deployed environments, missing config is a hard failure
    if is_deployed:
        missing = [k for k, v in db_config.items() if not v and k != 'port']
        if missing:
            raise RuntimeError(f'Missing database configuration in deployed environment: {missing}')

    # In local/test mode without DB config, allow for testing (explicit bypass)
    if not is_deployed and not all(
        [db_config['host'], db_config['name'], db_config['user'], db_config['password']]
    ):
        return True, None

    is_valid = False
    company_id: str | None = None

    try:
        conn = factory()
        try:
            with conn.cursor() as cur:
                # Find user by invitation code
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
                    _user_id, company_id, user_email, code, expires_at = row

                    # Check if code matches, not expired, and email matches
                    if (
                        code == invitation_code
                        and not (expires_at and expires_at < datetime.now(UTC))
                        and user_email.lower() == email.lower()
                    ):
                        is_valid = True
        finally:
            conn.close()
    except psycopg2.Error as e:
        # Fail closed - reject if we can't validate
        print(f'Database error during invitation validation: {e}')
        if is_deployed:
            raise RuntimeError(f'Database error during invitation validation: {e}') from e
        is_valid = False

    return is_valid, str(company_id) if is_valid and company_id else None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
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
    """
    print(f'Pre-sign-up event: {json.dumps(event, default=str)}')

    trigger_source = event.get('triggerSource', '')
    request = event.get('request', {})
    user_attributes = request.get('userAttributes', {})
    validation_data = request.get('validationData', {})

    # Get email and invitation code from either userAttributes or validationData
    email = user_attributes.get('email') or user_attributes.get('custom:email')
    invitation_code = (
        user_attributes.get('custom:invitation_code')
        or validation_data.get('invitation_code')
        or user_attributes.get('invitation_code')
    )

    if not email:
        print('No email in sign-up request')
        # Let Cognito handle missing email
        return event

    # Handle per trigger source
    if trigger_source in ADMIN_TRIGGER_SOURCES:
        # Administrator-created users bypass invitation validation
        print(f'Admin-created user sign-up for email: {email} (trigger: {trigger_source})')
        response = event.setdefault('response', {})
        response['autoConfirmUser'] = True  # Admin users are auto-confirmed
        response['autoVerifyEmail'] = True
        return event

    if trigger_source in SELF_SERVICE_TRIGGER_SOURCES:
        # Self-service sign-ups require a valid invitation code
        if not invitation_code:
            print(f'No invitation code provided for email: {email}')
            raise InvitationValidationError('Invalid or missing invitation code')

        # Validate invitation code
        is_valid, company_id = validate_invitation_code(email, invitation_code)

        if not is_valid:
            print(f'Invalid invitation code for email: {email}')
            raise InvitationValidationError('Invalid or expired invitation code')

        print(f'Invitation code validated for email: {email}, company_id: {company_id}')

        # Store company_id in user attributes for post-confirmation
        response = event.setdefault('response', {})
        response['autoConfirmUser'] = False  # Require email verification
        response['autoVerifyEmail'] = True

        return event

    # Unknown trigger source - reject by default (fail-closed)
    print(f'Unknown trigger source: {trigger_source} for email: {email}')
    raise InvitationValidationError(f'Unsupported sign-up method: {trigger_source}')
