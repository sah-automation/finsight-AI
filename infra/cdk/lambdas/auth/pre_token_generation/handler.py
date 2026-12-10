"""Pre-token-generation Lambda trigger for Cognito (V2_0 event).

Copies the user's Company and Role custom attributes into the access-token and
ID-token claims so that verified claims carry the Company on every request. The
backend authenticates requests with the Cognito *access* token, so the
``accessTokenGeneration`` override is the part that matters: the legacy V1_0
event can only customise the ID token, which is why the user pool attaches this
function with ``LambdaVersion: V2_0``.

Trigger sources handled (V2_0 names):
- TokenGeneration_Authentication
- TokenGeneration_RefreshTokens
- TokenGeneration_NewPasswordChallenge
- TokenGeneration_HostedAuth

Fail-open: missing attributes or malformed events return the event unchanged
with a warning log; the trigger must never block sign-in. Fail-open is safe
here because the backend treats unverified Company/Role claims as absent and
falls back to the database bootstrap path.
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

# V2_0 trigger sources that should have claims injected. Anything else
# (including client-credentials flows, which carry no user attributes) passes
# through unchanged.
HANDLED_TRIGGER_SOURCES = frozenset(
    {
        'TokenGeneration_Authentication',
        'TokenGeneration_RefreshTokens',
        'TokenGeneration_NewPasswordChallenge',
        'TokenGeneration_HostedAuth',
    }
)


def _get_user_attributes(event: dict[str, Any]) -> dict[str, Any]:
    """Extract user attributes from the trigger event."""
    request = event.get('request', {})
    return request.get('userAttributes') or {}


def _as_dict(value: Any) -> dict[str, Any] | None:
    """Return ``value`` when it is a dict, otherwise ``None``.

    Cognito serialises every optional container in the V2_0 response as an
    explicit ``null`` (for example ``{"claimsAndScopeOverrideDetails": null}``)
    rather than omitting it, so ``setdefault`` alone cannot be used: it returns
    the existing ``None`` instead of the default.
    """
    return value if isinstance(value, dict) else None


def _claims_override_details(event: dict[str, Any]) -> dict[str, Any]:
    """Get or create the V2_0 ``claimsAndScopeOverrideDetails`` container."""
    response = _as_dict(event.get('response'))
    if response is None:
        response = {}
        event['response'] = response

    claims_override = _as_dict(response.get('claimsAndScopeOverrideDetails'))
    if claims_override is None:
        claims_override = {}
        response['claimsAndScopeOverrideDetails'] = claims_override
    return claims_override


def _token_claims(claims_override: dict[str, Any], token_generation: str) -> dict[str, Any]:
    """Get or create one token generation's ``claimsToAddOrOverride`` map."""
    generation = _as_dict(claims_override.get(token_generation))
    if generation is None:
        generation = {}
        claims_override[token_generation] = generation

    claims = _as_dict(generation.get('claimsToAddOrOverride'))
    if claims is None:
        claims = {}
        generation['claimsToAddOrOverride'] = claims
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
    """Cognito Pre-token-generation (V2_0) Lambda trigger handler.

    Expected event structure (abridged; Cognito includes additional fields):

    {
        "version": "2",
        "triggerSource": "TokenGeneration_Authentication",
        "region": "us-east-1",
        "userPoolId": "us-east-1_xxxxxxxx",
        "userName": "uuid",
        "callerContext": {...},
        "request": {
            "userAttributes": {
                "sub": "uuid",
                "email": "user@example.com",
                "custom:company_id": "company-uuid",
                "custom:role": "company_admin"
            }
        },
        "response": {}
    }

    The handler adds ``response.claimsAndScopeOverrideDetails`` with
    ``accessTokenGeneration`` and ``idTokenGeneration`` claim maps.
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

        # If neither attribute is present, log warning and return unchanged.
        # This is the fail-open path - user may be platform-only or not yet
        # linked; the backend bootstrap path resolves identity from the DB.
        if not company_id and not role:
            logger.warning(
                'Pre-token-generation: user %s missing Company and Role attributes; '
                'returning event unchanged. Trigger source: %s',
                event.get('userName', 'unknown'),
                trigger_source,
            )
            return event

        # Inject claims into both the access token and the ID token. The access
        # token is the credential the backend verifies, so this is the important
        # one; the ID token keeps the two consistent for the web client.
        claims_override = _claims_override_details(event)
        _inject_claims(_token_claims(claims_override, 'accessTokenGeneration'), company_id, role)
        _inject_claims(_token_claims(claims_override, 'idTokenGeneration'), company_id, role)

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
