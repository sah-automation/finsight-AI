"""Post-confirmation Lambda trigger for Cognito.

Clears the invitation code, links Cognito identity (subject), and sets user ACTIVE.

Trigger sources handled:
- PostConfirmation_ConfirmSignUp: user confirmed email after self-service sign-up
- PostConfirmation_AdminCreateUser: administrator-created user (may not fire reliably)
- PostConfirmation_ExternalProvider: external identity provider confirmation

Fail-closed: missing configuration or database errors raise and fail the trigger.
Local/test bypass is controlled by explicit ENVIRONMENT=local marker.

Idempotent: only writes identity link when absent or matching the same subject.
Never overwrites a different existing identity link.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

import psycopg2


class DatabaseConnectionFactory(Protocol):
    """Protocol for database connection factory."""

    def __call__(self) -> psycopg2.extensions.connection: ...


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


def clear_invitation_code_and_activate(
    email: str,
    cognito_sub: str,
    connection_factory: DatabaseConnectionFactory | None = None,
) -> tuple[bool, str | None]:
    """Clear invitation code, link Cognito identity, and set user ACTIVE.

    Idempotent: only writes identity_id when it is NULL or already equals cognito_sub.
    Never overwrites a different existing identity_id.

    Args:
        email: User's email address
        cognito_sub: Cognito subject (sub claim) - authoritative identifier
        connection_factory: Optional factory for testing (uses module default if None)

    Returns:
        tuple: (success, company_id)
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

    try:
        conn = factory()
        try:
            with conn.cursor() as cur:
                # Find user by email (case-insensitive)
                cur.execute(
                    """
                    SELECT u.id, u.company_id, u.email, u.identity_id, u.status
                    FROM users u
                    WHERE LOWER(u.email) = LOWER(%s)
                    """,
                    (email,),
                )
                row = cur.fetchone()
                if not row:
                    print(f'User not found for email: {email}')
                    return False, None

                user_id, company_id, _user_email, existing_identity_id, _status = row

                # Idempotent check: only update if identity_id is NULL or matches
                if existing_identity_id and existing_identity_id != cognito_sub:
                    print(
                        f'User {user_id} already linked to different identity '
                        f'({existing_identity_id}), not overwriting with {cognito_sub}'
                    )
                    return False, str(company_id) if company_id else None

                # Clear invitation code and expiry, link identity, set active
                cur.execute(
                    """
                    UPDATE users
                    SET invitation_code = NULL,
                        invitation_expires_at = NULL,
                        identity_id = %s,
                        status = 'active',
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (cognito_sub, user_id),
                )

                conn.commit()
                print(f'User {user_id} linked to Cognito identity {cognito_sub} and activated')
                return True, str(company_id) if company_id else None
        finally:
            conn.close()
    except psycopg2.Error as e:
        print(f'Database error during post-confirmation: {e}')
        if is_deployed:
            raise RuntimeError(f'Database error during post-confirmation: {e}') from e
        return False, None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Cognito Post-confirmation Lambda trigger handler.

    Expected event structure:
    {
        "version": "1",
        "triggerSource": "PostConfirmation_ConfirmSignUp"
                         | "PostConfirmation_AdminCreateUser"
                         | "PostConfirmation_ExternalProvider",
        "region": "us-east-1",
        "userPoolId": "us-east-1_xxxxxxxx",
        "userName": "uuid (Cognito sub)",
        "callerContext": {...},
        "request": {
            "userAttributes": {
                "email": "user@example.com",
                "sub": "uuid",
                "custom:company_id": "uuid",
                ...
            }
        },
        "response": {}
    }
    """
    print(f'Post-confirmation event: {json.dumps(event, default=str)}')

    request = event.get('request', {})
    user_attributes = request.get('userAttributes', {})

    # Get email and Cognito sub (authoritative subject)
    email = user_attributes.get('email')
    cognito_sub = user_attributes.get('sub') or event.get('userName')

    if not email:
        print('No email in post-confirmation event')
        # Fail closed in deployed environments
        _, is_deployed = _resolve_config()
        if is_deployed:
            raise RuntimeError('Missing email in post-confirmation event')
        return event

    if not cognito_sub:
        print('No Cognito sub in post-confirmation event')
        _, is_deployed = _resolve_config()
        if is_deployed:
            raise RuntimeError('Missing Cognito sub in post-confirmation event')
        return event

    # Clear invitation code and activate user
    success, _company_id = clear_invitation_code_and_activate(email, cognito_sub)

    if not success:
        print(f'Failed to clear invitation code and activate user: {email}')
        # In deployed environments, this is a hard failure
        _, is_deployed = _resolve_config()
        if is_deployed:
            raise RuntimeError(f'Failed to link identity for user: {email}')
    else:
        print(f'User {email} activated and linked to Cognito identity {cognito_sub}')

    return event
