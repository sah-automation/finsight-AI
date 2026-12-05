"""Pre-sign-up Lambda trigger for Cognito.

Validates that the invitation code exists, is not expired, and matches the email.
Rejects the sign-up if validation fails.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

import boto3
import psycopg2
from botocore.config import Config


class InvitationValidationError(Exception):
    """Raised when invitation code validation fails."""


# Database connection for validating invitation code
# In production, this would use a connection pool or RDS Proxy
# For Lambda, we'll use a simple approach with environment variables

cognito_client = boto3.client('cognito-idp', config=Config(retries={'max_attempts': 3}))

# Database configuration from environment
DB_HOST = os.environ.get('DB_HOST')
DB_PORT = os.environ.get('DB_PORT', '5432')
DB_NAME = os.environ.get('DB_NAME')
DB_USER = os.environ.get('DB_USER')
DB_PASSWORD = os.environ.get('DB_PASSWORD')
DB_SSL_MODE = os.environ.get('DB_SSL_MODE', 'require')


def get_db_connection() -> psycopg2.extensions.connection:
    """Create a database connection."""
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        sslmode=DB_SSL_MODE,
    )


def validate_invitation_code(email: str, invitation_code: str) -> tuple[bool, str | None]:
    """Validate the invitation code against the database.

    Returns:
        tuple: (is_valid, company_id) - company_id is returned if valid for linking
    """
    # In test/local environments without DB, allow for testing
    if not all([DB_HOST, DB_NAME, DB_USER, DB_PASSWORD]):
        return True, None

    is_valid = False
    company_id: str | None = None

    try:
        conn = get_db_connection()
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
        print(f'Database error during invitation validation: {e}')
        # Fail closed - reject if we can't validate
        is_valid = False

    return is_valid, str(company_id) if is_valid and company_id else None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Cognito Pre-sign-up Lambda trigger handler.

    Expected event structure:
    {
        "version": "1",
        "triggerSource": "PreSignUp_SignUp",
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

    if not invitation_code:
        print(f'No invitation code provided for email: {email}')
        # Reject sign-up - no invitation code
        raise InvitationValidationError('Invalid or missing invitation code')

    # Validate invitation code
    is_valid, company_id = validate_invitation_code(email, invitation_code)

    if not is_valid:
        print(f'Invalid invitation code for email: {email}')
        raise InvitationValidationError('Invalid or expired invitation code')

    print(f'Invitation code validated for email: {email}, company_id: {company_id}')

    # Store company_id in user attributes for post-confirmation
    # We'll use a custom attribute to pass it through
    response = event.setdefault('response', {})
    response['autoConfirmUser'] = False  # Require email verification
    response['autoVerifyEmail'] = True

    # Add company_id to response for post-confirmation (via clientMetadata or custom attribute)
    # Note: Cognito doesn't easily pass data between triggers,
    # so we'll re-validate in post-confirmation

    return event
