"""Post-confirmation Lambda trigger for Cognito.

Deletes the invitation code, calls link_identity, sets user ACTIVE.
"""

from __future__ import annotations

import json
import os
from typing import Any

import boto3
import psycopg2
from botocore.config import Config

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


def clear_invitation_code_and_activate(email: str, cognito_sub: str) -> tuple[bool, str | None]:
    """Clear invitation code, link Cognito identity, and set user ACTIVE.

    Returns:
        tuple: (success, company_id)
    """
    if not all([DB_HOST, DB_NAME, DB_USER, DB_PASSWORD]):
        # In test/local environments without DB, allow for testing
        return True, None

    try:
        conn = get_db_connection()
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

                user_id, company_id, _user_email, _identity_id, _status = row

                # Clear invitation code and expiry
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

                # Also update the company's partition if needed
                # (The user is now linked and active)

                conn.commit()
                print(f'User {user_id} linked to Cognito identity {cognito_sub} and activated')
                return True, str(company_id)
        finally:
            conn.close()
    except psycopg2.Error as e:
        print(f'Database error during post-confirmation: {e}')
        return False, None


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Cognito Post-confirmation Lambda trigger handler.

    Expected event structure:
    {
        "version": "1",
        "triggerSource": "PostConfirmation_ConfirmSignUp",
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

    # Get email and Cognito sub
    email = user_attributes.get('email')
    cognito_sub = user_attributes.get('sub') or event.get('userName')

    if not email:
        print('No email in post-confirmation event')
        return event

    if not cognito_sub:
        print('No Cognito sub in post-confirmation event')
        return event

    # Clear invitation code and activate user
    success, _company_id = clear_invitation_code_and_activate(email, cognito_sub)

    if not success:
        print(f'Failed to clear invitation code and activate user: {email}')
        # Don't fail the trigger - user is already confirmed in Cognito
        # But log the error for manual intervention
    else:
        print(f'User {email} activated and linked to Cognito identity {cognito_sub}')

    return event
