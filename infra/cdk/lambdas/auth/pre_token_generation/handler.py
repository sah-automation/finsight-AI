"""Pre-token-generation Lambda trigger for Cognito.

Copies the user's Company and Role custom attributes into the access token
and ID token claims so that verified claims carry the Company on every request.

Trigger sources handled:
- TokenRefresh_Authentication
- Authentication
- NewPasswordChallenge

Fail-open: missing attributes or malformed events return the event unchanged
with a warning log; the trigger must never block sign-in.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Custom attribute names in Cognito (prefix with 'custom:')
CUSTOM_COMPANY_ID = 'custom:company_id'
CUSTOM_ROLE = 'custom:role'

# Claim names to inject into tokens (match existing claim mapper contract)
CLAIM_COMPANY_ID = 'custom:company_id'
CLAIM_ROLE = 'custom:role'

# Trigger sources that should have claims injected
HANDLED_TRIGGER_SOURCES = frozenset(
    {
        'TokenRefresh_Authentication',
        'Authentication',
        'NewPasswordChallenge',
    }
)


def _get_user_attributes(event: dict[str, Any]) -> dict[str, Any]:
    """Extract user attributes from the trigger event."""
    request = event.get('request', {})
    return request.get('userAttributes', {})


def _get_response_claims(event: dict[str, Any]) -> dict[str, Any]:
    """Get or create the response claims object for both access and ID tokens."""
    response = event.setdefault('response', {})
    claims = response.setdefault('claimsOverrideDetails', {})
    # Ensure both token types get the claims
    claims.setdefault('claimsToAddOrOverride', {})
    claims.setdefault('idTokenGeneration', {})
    claims['idTokenGeneration'].setdefault('claimsToAddOrOverride', {})
    return claims


def _inject_claims(
    claims_dict: dict[str, Any],
    company_id: str | None,
    role: str | None,
) -> None:
    """Inject Company and Role into the claims dict if present."""
    if company_id:
        claims_dict[CLAIM_COMPANY_ID] = company_id
    if role:
        claims_dict[CLAIM_ROLE] = role


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Cognito Pre-token-generation Lambda trigger handler.

    Expected event structure:
    {
        "version": "1",
        "triggerSource": "TokenRefresh_Authentication",
        "region": "us-east-1",
        "userPoolId": "us-east-1_xxxxxxxx",
        "userName": "uuid",
        "callerContext": {...},
        "request": {
            "userAttributes": {
                "sub": "uuid",
                "email": "user@example.com",
                "custom:company_id": "company-uuid",
                "custom:role": "company_admin",
                "cognito:groups": ["company_admin"]
            }
        },
        "response": {
            "claimsOverrideDetails": {
                "claimsToAddOrOverride": {},
                "idTokenGeneration": {
                    "claimsToAddOrOverride": {}
                }
            }
        }
    }
    """
    trigger_source = event.get('triggerSource', '')

    # Only handle specific trigger sources; pass through others unchanged
    if trigger_source not in HANDLED_TRIGGER_SOURCES:
        logger.info(
            'Pre-token-generation: trigger source %s not handled, passing through',
            trigger_source,
        )
        return event

    try:
        user_attributes = _get_user_attributes(event)

        # Extract Company and Role from user attributes
        company_id = user_attributes.get(CUSTOM_COMPANY_ID)
        role = user_attributes.get(CUSTOM_ROLE)

        # Also check for alias attributes (without 'custom:' prefix)
        if not company_id:
            company_id = user_attributes.get('company_id')
        if not role:
            role = user_attributes.get('role')

        # If neither attribute is present, log warning and return unchanged
        # This is the fail-open path - user may be platform-only or not yet linked
        if not company_id and not role:
            logger.warning(
                'Pre-token-generation: user %s missing Company and Role attributes; '
                'returning event unchanged. Trigger source: %s',
                event.get('userName', 'unknown'),
                trigger_source,
            )
            return event

        # Inject claims into both access token and ID token
        claims_override = _get_response_claims(event)

        # Access token claims
        access_claims = claims_override['claimsToAddOrOverride']
        _inject_claims(access_claims, company_id, role)

        # ID token claims
        id_token_claims = claims_override['idTokenGeneration']['claimsToAddOrOverride']
        _inject_claims(id_token_claims, company_id, role)

        logger.info(
            'Pre-token-generation: injected Company=%s, Role=%s for user %s (trigger: %s)',
            company_id,
            role,
            event.get('userName', 'unknown'),
            trigger_source,
        )

    except Exception as exc:  # noqa: BLE001 - fail open, never block token generation
        logger.warning(
            'Pre-token-generation: unexpected error for user %s (trigger: %s): %s; '
            'returning event unchanged',
            event.get('userName', 'unknown'),
            trigger_source,
            exc,
        )
        # Fail open - return event unchanged so token generation proceeds

    return event
