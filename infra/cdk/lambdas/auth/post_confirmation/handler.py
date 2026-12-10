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

import os
from typing import Any, Protocol

import psycopg2
from shared_config import DatabaseConfig, DeploymentConfig
from shared_config.retry import with_db_retry


class DatabaseConnectionFactory(Protocol):
    """Protocol for database connection factory."""

    def __call__(self) -> psycopg2.extensions.connection: ...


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


def _get_user_by_email(
    factory: DatabaseConnectionFactory,
    email: str,
    company_id: str | None = None,
) -> tuple[str, str | None, str | None, str | None] | None:
    """Look up a user by email (case-insensitive), optionally scoped to a company.

    Exactly one row must match: an email is only unique per company, so an
    unscoped lookup that returns several companies is ambiguous and must fail
    closed rather than link the wrong company's record.

    Args:
        factory: Database connection factory.
        email: User's email address.
        company_id: Optional company id from the trigger event's custom attribute.

    Returns:
        Tuple of (user_id, company_id, identity_id, status) or None if not found.

    Raises:
        RuntimeError: If more than one user row matches.
    """
    conn = factory()
    try:
        with conn.cursor() as cur:
            if company_id:
                cur.execute(
                    """
                    SELECT u.id, u.company_id, u.identity_id, u.status
                    FROM users u
                    WHERE LOWER(u.email) = LOWER(%s) AND u.company_id = %s
                    """,
                    (email, company_id),
                )
            else:
                cur.execute(
                    """
                    SELECT u.id, u.company_id, u.identity_id, u.status
                    FROM users u
                    WHERE LOWER(u.email) = LOWER(%s)
                    """,
                    (email,),
                )
            rows = cur.fetchall()
    finally:
        conn.close()

    if not rows:
        return None
    if len(rows) > 1:
        raise RuntimeError(
            'Ambiguous post-confirmation lookup: multiple users match '
            f'email={email!r} company_id={company_id!r}'
        )
    return rows[0]  # type: ignore[return-value]


def _update_user_identity(
    factory: DatabaseConnectionFactory,
    user_id: str,
    cognito_sub: str,
) -> bool:
    """Clear invitation code, link identity, and activate user.

    Args:
        factory: Database connection factory.
        user_id: User's database ID.
        cognito_sub: Cognito subject (sub claim).

    Returns:
        True if update succeeded, False otherwise.
    """
    conn = factory()
    try:
        with conn.cursor() as cur:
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
            return cur.rowcount > 0
    finally:
        conn.close()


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


def _validate_config_and_bypass(is_deployed: bool) -> bool:
    """Validate config for deployed environments or check local bypass.

    Args:
        is_deployed: Whether running in deployed environment.

    Returns:
        True if should bypass (local mode without DB config), False otherwise.
    """
    if is_deployed:
        _validate_deployed_config()
        return False
    return _check_local_bypass()


def _find_user_or_return_false(
    factory: DatabaseConnectionFactory,
    email: str,
    company_id: str | None = None,
) -> tuple[str, str | None, str | None] | None:
    """Find user by email or return None.

    Args:
        factory: Database connection factory.
        email: User's email address.
        company_id: Optional company id from the trigger event.

    Returns:
        Tuple of (user_id, company_id, existing_identity_id) or None if not found.
    """
    row = _get_user_by_email(factory, email, company_id)
    if not row:
        print('Post-confirmation lookup found no matching user')
        return None
    return row


def _check_identity_link(
    existing_identity_id: str | None,
    cognito_sub: str,
    company_id: str | None,
) -> tuple[bool, str | None] | None:
    """Check if identity link is valid (idempotent or new).

    Args:
        existing_identity_id: Existing identity ID from database.
        cognito_sub: Cognito subject to link.
        company_id: Company ID.

    Returns:
        Tuple of (should_skip, company_id) if should skip, None otherwise.
    """
    if existing_identity_id and existing_identity_id != cognito_sub:
        print(
            'Post-confirmation: existing identity link differs from the trigger sub; '
            'not overwriting'
        )
        return False, str(company_id) if company_id else None
    return None


def _execute_identity_link(
    factory: DatabaseConnectionFactory,
    user_id: str,
    cognito_sub: str,
) -> bool:
    """Execute the identity link update.

    Args:
        factory: Database connection factory.
        user_id: User's database ID.
        cognito_sub: Cognito subject.

    Returns:
        True if update succeeded.
    """
    success = _update_user_identity(factory, user_id, cognito_sub)
    if success:
        print('Post-confirmation: user linked to Cognito identity and activated')
    return success


def clear_invitation_code_and_activate(
    email: str,
    cognito_sub: str,
    factory: DatabaseConnectionFactory,
    is_deployed: bool,
    company_id: str | None = None,
) -> tuple[bool, str | None]:
    """Clear invitation code, link Cognito identity, and set user ACTIVE.

    Idempotent: only writes identity_id when it is NULL or already equals cognito_sub.
    Never overwrites a different existing identity_id.

    Args:
        email: User's email address.
        cognito_sub: Cognito subject (sub claim) - authoritative identifier.
        factory: Database connection factory.
        is_deployed: Whether running in deployed environment.
        company_id: Optional company id from the trigger event; scopes the lookup
            so an email shared across companies cannot link the wrong row.

    Returns:
        Tuple of (success, company_id).
    """
    # Validate DB config for deployed environments or check local bypass
    if _validate_config_and_bypass(is_deployed):
        return True, None

    try:
        user_data = _find_user_or_return_false(factory, email, company_id)
        if user_data is None:
            return False, None

        user_id, company_id, existing_identity_id, _status = user_data

        # Idempotent check: only update if identity_id is NULL or matches
        identity_check = _check_identity_link(existing_identity_id, cognito_sub, company_id)
        if identity_check is not None:
            return identity_check

        # Clear invitation code and expiry, link identity, set active
        success = _execute_identity_link(factory, user_id, cognito_sub)

        return success, str(company_id) if company_id else None
    except psycopg2.Error as e:
        print(f'Database error during post-confirmation: {e}')
        if is_deployed:
            raise RuntimeError(f'Database error during post-confirmation: {e}') from e
        # In local mode with DB config, fail open on database errors
        return False, None


def _get_email_from_event(event: dict[str, Any]) -> str | None:
    """Extract email from Cognito event.

    Args:
        event: Cognito event.

    Returns:
        Email address or None if not present.
    """
    request = event.get('request', {})
    user_attributes = request.get('userAttributes', {})
    return user_attributes.get('email')


def _get_company_id_from_event(event: dict[str, Any]) -> str | None:
    """Extract the custom Company attribute from the event, if present.

    The attribute is set when the user is created. It scopes the database
    lookup so an email shared by two companies cannot link the wrong row.
    """
    request = event.get('request', {})
    user_attributes = request.get('userAttributes') or {}
    return user_attributes.get('custom:company_id') or user_attributes.get('company_id')


def _get_cognito_sub_from_event(event: dict[str, Any]) -> str | None:
    """Extract the Cognito subject from the event's user attributes.

    ``event['userName']`` is the pool username, and this pool signs in by email,
    so ``userName`` is an email address — never an identity. Only the ``sub``
    attribute is authoritative.

    Args:
        event: Cognito event.

    Returns:
        Cognito sub or None if not present.
    """
    request = event.get('request', {})
    user_attributes = request.get('userAttributes', {})
    return user_attributes.get('sub')


def _validate_required_field(
    value: str | None,
    field_name: str,
    is_deployed: bool,
) -> str:
    """Validate a required field, raising in deployed mode or returning empty string in local mode.

    Args:
        value: Field value.
        field_name: Field name for error message.
        is_deployed: Whether running in deployed environment.

    Returns:
        The value if present, empty string in local mode.

    Raises:
        RuntimeError: If value is missing in deployed environment.
    """
    if not value:
        print(f'No {field_name} in post-confirmation event')
        if is_deployed:
            raise RuntimeError(f'Missing {field_name} in post-confirmation event')
        return ''
    return value


def _validate_event_has_email_and_sub(
    event: dict[str, Any],
    is_deployed: bool,
) -> tuple[str, str]:
    """Extract and validate email and Cognito sub from event.

    Args:
        event: Cognito event.
        is_deployed: Whether running in deployed environment.

    Returns:
        Tuple of (email, cognito_sub).

    Raises:
        RuntimeError: If email or sub is missing in deployed environment.
    """
    email = _get_email_from_event(event)
    cognito_sub = _get_cognito_sub_from_event(event)

    email = _validate_required_field(email, 'email', is_deployed)
    cognito_sub = _validate_required_field(cognito_sub, 'Cognito sub', is_deployed)

    return email, cognito_sub


def _handle_link_failure(
    success: bool,
    is_deployed: bool,
) -> None:
    """Handle the result of identity linking.

    Args:
        success: Whether linking succeeded.
        is_deployed: Whether running in deployed environment.

    Raises:
        RuntimeError: If linking failed in deployed environment.
    """
    if not success:
        print('Post-confirmation: failed to clear invitation code and activate user')
        if is_deployed:
            raise RuntimeError('Failed to link identity for post-confirmation user')
    else:
        print('Post-confirmation: user activated and linked to Cognito identity')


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


def _extract_email_and_sub(
    event: dict[str, Any],
    is_deployed: bool,
) -> tuple[str, str]:
    """Extract email and Cognito sub from event.

    Args:
        event: Cognito event.
        is_deployed: Whether running in deployed environment.

    Returns:
        Tuple of (email, cognito_sub).
    """
    return _validate_event_has_email_and_sub(event, is_deployed)


def _process_user_activation(
    email: str,
    cognito_sub: str,
    connection_factory: DatabaseConnectionFactory,
    is_deployed: bool,
    company_id: str | None = None,
) -> tuple[bool, str | None]:
    """Process user activation: clear invitation code and link identity.

    Args:
        email: User's email address.
        cognito_sub: Cognito subject.
        connection_factory: Database connection factory.
        is_deployed: Whether running in deployed environment.
        company_id: Optional company id from the trigger event.

    Returns:
        Tuple of (success, company_id).
    """
    return clear_invitation_code_and_activate(
        email, cognito_sub, connection_factory, is_deployed, company_id
    )


def handler(
    event: dict[str, Any],
    context: Any,
    factory: DatabaseConnectionFactory | None = None,
) -> dict[str, Any]:
    """Cognito Post-confirmation Lambda trigger handler.

    Expected event structure:
    {
        "version": "1",
        "triggerSource": "PostConfirmation_ConfirmSignUp"
                         | "PostConfirmation_AdminCreateUser"
                         | "PostConfirmation_ExternalProvider",
        "region": "us-east-1",
        "userPoolId": "us-east-1_xxxxxxxx",
        "userName": "<pool username; this pool uses email>",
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

    Args:
        event: Cognito event.
        context: Lambda context.
        factory: Optional database connection factory (for testing).

    Returns:
        The event (unchanged).
    """
    # Never log the full event: it contains the user's email address and other
    # personal data. Log only non-sensitive routing fields.
    print(
        f'Post-confirmation trigger received: source={event.get("triggerSource", "")!r} '
        f'hasEmail={bool(_get_email_from_event(event))!r} '
        f'hasSub={bool(_get_cognito_sub_from_event(event))!r}'
    )

    db_config, deploy_config = _resolve_config()
    connection_factory = _create_connection_factory(factory, db_config)
    email, cognito_sub = _extract_email_and_sub(event, deploy_config.is_deployed)
    company_id = _get_company_id_from_event(event)

    # If missing required fields in local mode, return early
    if not email or not cognito_sub:
        return event

    # Clear invitation code and activate user
    success, _company_id = _process_user_activation(
        email, cognito_sub, connection_factory, deploy_config.is_deployed, company_id
    )

    # Handle result
    _handle_link_failure(success, deploy_config.is_deployed)

    return event
