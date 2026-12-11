"""Unit tests for the pre-token-generation Lambda trigger handler (V2_0).

The user pool attaches this function with ``LambdaVersion: V2_0`` so the
handler must emit the V2_0 response shape and recognise V2_0 trigger sources.
The backend verifies the Cognito *access* token, so the access-token claims are
asserted explicitly.

Coverage:
- Company and Role attributes -> claims injected for both access and ID tokens
- Unhandled trigger source -> event returned unchanged
- Missing attributes -> event returned unchanged (fail-open)
- Malformed event -> event returned unchanged without raising
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from infra.cdk.lambdas.auth.pre_token_generation.handler import handler


class TestPreTokenGenerationHandler:
    def _base_event(self, **overrides: Any) -> dict[str, Any]:
        event: dict[str, Any] = {
            'version': '2',
            'triggerSource': 'TokenGeneration_Authentication',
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

    def _claims(self, result: dict[str, Any], token_generation: str) -> dict[str, str]:
        return (
            result.get('response', {})
            .get('claimsAndScopeOverrideDetails', {})
            .get(token_generation, {})
            .get('claimsToAddOrOverride', {})
        )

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

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-123'
        assert access_claims.get('custom:role') == 'company_admin'

        id_claims = self._claims(result, 'idTokenGeneration')
        assert id_claims.get('custom:company_id') == 'company-123'
        assert id_claims.get('custom:role') == 'company_admin'

    def test_uses_v2_override_shape(self) -> None:
        """The response must use claimsAndScopeOverrideDetails, not V1_0 keys."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'custom:company_id': 'company-123',
                    'custom:role': 'company_admin',
                }
            }
        )

        response = handler(event, SimpleNamespace())['response']

        assert 'claimsAndScopeOverrideDetails' in response
        assert 'claimsOverrideDetails' not in response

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

        access_claims = self._claims(result, 'accessTokenGeneration')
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

        # Event should be returned unchanged (no override details added)
        assert result == event

    def test_returns_event_unchanged_for_unhandled_trigger_source(self) -> None:
        """Trigger sources not in HANDLED_TRIGGER_SOURCES pass through unchanged."""
        event = self._base_event(
            triggerSource='TokenGeneration_ClientCredentials',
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
        event: dict[str, Any] = {
            'version': '2',
            'triggerSource': 'TokenGeneration_Authentication',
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
        """TokenGeneration_Authentication is handled and injects claims."""
        event = self._base_event(
            triggerSource='TokenGeneration_Authentication',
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

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-789'
        assert access_claims.get('custom:role') == 'corporate_finance_planners'

    def test_handles_refresh_tokens_trigger_source(self) -> None:
        """TokenGeneration_RefreshTokens is handled and injects claims."""
        event = self._base_event(
            triggerSource='TokenGeneration_RefreshTokens',
            request={
                'userAttributes': {
                    'custom:company_id': 'company-refresh',
                    'custom:role': 'audit_compliance',
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-refresh'
        assert access_claims.get('custom:role') == 'audit_compliance'

    def test_handles_new_password_challenge_trigger_source(self) -> None:
        """TokenGeneration_NewPasswordChallenge is handled and injects claims."""
        event = self._base_event(
            triggerSource='TokenGeneration_NewPasswordChallenge',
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

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-999'
        assert access_claims.get('custom:role') == 'executive_leadership'

    def test_handles_hosted_auth_trigger_source(self) -> None:
        """TokenGeneration_HostedAuth is handled and injects claims."""
        event = self._base_event(
            triggerSource='TokenGeneration_HostedAuth',
            request={
                'userAttributes': {
                    'custom:company_id': 'company-hosted',
                    'custom:role': 'company_admin',
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-hosted'
        assert access_claims.get('custom:role') == 'company_admin'

    def test_handles_cognito_null_claims_and_scope_override_details(self) -> None:
        """Cognito sends ``response.claimsAndScopeOverrideDetails: null``.

        This is the exact event shape observed in production for the V2_0
        trigger. The handler must replace the null with a dict instead of
        raising ``'NoneType' object has no attribute 'setdefault'`` and
        silently failing open (leaving the access token without claims).
        """
        event = self._base_event(
            request={
                'userAttributes': {
                    'sub': 'test-user-sub',
                    'email': 'test@example.com',
                    'custom:company_id': 'company-real',
                    'custom:role': 'company_admin',
                }
            },
            response={'claimsAndScopeOverrideDetails': None},
        )

        result = handler(event, SimpleNamespace())

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-real'
        assert access_claims.get('custom:role') == 'company_admin'

    def test_handles_null_token_generation_containers(self) -> None:
        """A null access/id token generation container is replaced with a dict."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'custom:company_id': 'company-null',
                    'custom:role': 'audit_compliance',
                }
            },
            response={
                'claimsAndScopeOverrideDetails': {
                    'accessTokenGeneration': None,
                    'idTokenGeneration': None,
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-null'
        assert access_claims.get('custom:role') == 'audit_compliance'

        id_claims = self._claims(result, 'idTokenGeneration')
        assert id_claims.get('custom:company_id') == 'company-null'

    def test_handles_null_claims_to_add_or_override(self) -> None:
        """A null claimsToAddOrOverride map is replaced with a dict."""
        event = self._base_event(
            request={
                'userAttributes': {
                    'custom:company_id': 'company-claims-null',
                    'custom:role': 'executive_leadership',
                }
            },
            response={
                'claimsAndScopeOverrideDetails': {
                    'accessTokenGeneration': {'claimsToAddOrOverride': None},
                    'idTokenGeneration': {'claimsToAddOrOverride': None},
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:company_id') == 'company-claims-null'
        assert access_claims.get('custom:role') == 'executive_leadership'

    def test_preserves_existing_claims_override_details(self) -> None:
        """Existing claims are preserved and extended."""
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
                'claimsAndScopeOverrideDetails': {
                    'accessTokenGeneration': {
                        'claimsToAddOrOverride': {'custom:existing': 'value'}
                    },
                    'idTokenGeneration': {
                        'claimsToAddOrOverride': {'custom:id_existing': 'id_value'}
                    },
                }
            },
        )

        result = handler(event, SimpleNamespace())

        access_claims = self._claims(result, 'accessTokenGeneration')
        assert access_claims.get('custom:existing') == 'value'
        assert access_claims.get('custom:company_id') == 'company-123'

        id_claims = self._claims(result, 'idTokenGeneration')
        assert id_claims.get('custom:id_existing') == 'id_value'
        assert id_claims.get('custom:company_id') == 'company-123'
