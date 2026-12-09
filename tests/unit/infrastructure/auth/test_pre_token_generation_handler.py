"""Unit tests for the pre-token-generation Lambda trigger handler.

Tests the handler's response payload for various event shapes:
- Event with Company and Role attributes -> claims injected for both tokens
- Event without Company/Role attributes -> event returned unchanged (fail-open)
- Malformed event -> event returned unchanged without raising
"""

from __future__ import annotations

from types import SimpleNamespace

from infra.cdk.lambdas.auth.pre_token_generation.handler import handler


class TestPreTokenGenerationHandler:
    def _base_event(self, **overrides: dict) -> dict:
        event = {
            'version': '1',
            'triggerSource': 'TokenRefresh_Authentication',
            'region': 'us-east-1',
            'userPoolId': 'us-east-1_TestPool',
            'userName': 'test-user-sub',
            'callerContext': {},
            'request': {
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                }
            },
            'response': {},
        }
        if overrides:
            # Deep merge for nested dicts
            for key, value in overrides.items():
                if key in event and isinstance(event[key], dict) and isinstance(value, dict):
                    event[key].update(value)
                else:
                    event[key] = value
        return event

    def test_injects_company_and_role_into_access_and_id_token_claims(self) -> None:
        """Given Company and Role attributes, both access and ID tokens get the claims."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'custom:company_id': 'company-123',
                    'custom:role': 'company_admin',
                }
            }
        )

        result = handler(event, SimpleNamespace())

        # Check access token claims
        access_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('claimsToAddOrOverride', {})
        )
        assert access_claims.get('custom:company_id') == 'company-123'
        assert access_claims.get('custom:role') == 'company_admin'

        # Check ID token claims
        id_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('idTokenGeneration', {})
            .get('claimsToAddOrOverride', {})
        )
        assert id_claims.get('custom:company_id') == 'company-123'
        assert id_claims.get('custom:role') == 'company_admin'

    def test_injects_alias_attributes_without_custom_prefix(self) -> None:
        """Alias attributes (company_id, role) without 'custom:' prefix are also used."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'company_id': 'company-456',
                    'role': 'audit_compliance',
                }
            }
        )

        result = handler(event, SimpleNamespace())

        access_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('claimsToAddOrOverride', {})
        )
        assert access_claims.get('custom:company_id') == 'company-456'
        assert access_claims.get('custom:role') == 'audit_compliance'

    def test_returns_event_unchanged_when_no_company_or_role(self) -> None:
        """Given event without Company or Role attributes, returns event unchanged (fail-open)."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                }
            }
        )

        result = handler(event, SimpleNamespace())

        # Event should be returned unchanged (no claimsOverrideDetails added)
        assert result == event

    def test_returns_event_unchanged_for_unhandled_trigger_source(self) -> None:
        """Trigger sources not in HANDLED_TRIGGER_SOURCES pass through unchanged."""
        event = self._base_event(
            triggerSource='CustomMessage_SignUp',
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'custom:company_id': 'company-123',
                    'custom:role': 'company_admin',
                }
            },
        )

        result = handler(event, SimpleNamespace())

        assert result == event

    def test_returns_event_unchanged_on_malformed_event(self) -> None:
        """Malformed event (missing request, userAttributes) returns unchanged without raising."""
        event = {
            'version': '1',
            'triggerSource': 'TokenRefresh_Authentication',
            # Missing 'request' and 'userAttributes'
        }

        result = handler(event, SimpleNamespace())

        assert result == event

    def test_returns_event_unchanged_on_none_user_attributes(self) -> None:
        """Event with None userAttributes returns unchanged without raising."""
        event = self._base_event(request={'userAttributes': None})

        result = handler(event, SimpleNamespace())

        assert result == event

    def test_handles_authentication_trigger_source(self) -> None:
        """Authentication trigger source is handled and injects claims."""
        event = self._base_event(
            triggerSource='Authentication',
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'custom:company_id': 'company-789',
                    'custom:role': 'corporate_finance_planners',
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('claimsToAddOrOverride', {})
        )
        assert access_claims.get('custom:company_id') == 'company-789'
        assert access_claims.get('custom:role') == 'corporate_finance_planners'

    def test_handles_new_password_challenge_trigger_source(self) -> None:
        """NewPasswordChallenge trigger source is handled and injects claims."""
        event = self._base_event(
            triggerSource='NewPasswordChallenge',
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'custom:company_id': 'company-999',
                    'custom:role': 'executive_leadership',
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('claimsToAddOrOverride', {})
        )
        assert access_claims.get('custom:company_id') == 'company-999'
        assert access_claims.get('custom:role') == 'executive_leadership'

    def test_preserves_existing_claims_override_details(self) -> None:
        """Existing claimsOverrideDetails in response are preserved and extended."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'custom:company_id': 'company-123',
                    'custom:role': 'company_admin',
                }
            },
            response={
                'claimsOverrideDetails': {
                    'claimsToAddOrOverride': {'custom:existing': 'value'},
                    'idTokenGeneration': {
                        'claimsToAddOrOverride': {'custom:id_existing': 'id_value'}
                    },
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('claimsToAddOrOverride', {})
        )
        assert access_claims.get('custom:existing') == 'value'
        assert access_claims.get('custom:company_id') == 'company-123'

        id_claims = (
            result.get('response', {})
            .get('claimsOverrideDetails', {})
            .get('idTokenGeneration', {})
            .get('claimsToAddOrOverride', {})
        )
        assert id_claims.get('custom:id_existing') == 'id_value'
        assert id_claims.get('custom:company_id') == 'company-123'
