"""Unit tests for the pre-sign-up Lambda handler.

Tests the handler logic with a fake database connection factory to avoid
any real database dependency. The tests cover:
- Per-trigger-source behavior (admin vs self-service)
- Invitation code validation (valid, invalid, expired, missing)
- Fail-closed behavior in deployed environments
- Explicit local/test bypass via ENVIRONMENT marker
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest


# Mock psycopg2 before importing handler
class Psycopg2Error(Exception):
    pass


mock_psycopg2 = MagicMock()
mock_psycopg2.Error = Psycopg2Error
sys.modules['psycopg2'] = mock_psycopg2
sys.modules['psycopg2.extensions'] = MagicMock()

# Import the handler module using importlib to avoid sys.modules conflicts
import importlib.util
from pathlib import Path

HANDLER_PATH = (
    Path(__file__).resolve().parents[3].parents[1]
    / 'infra'
    / 'cdk'
    / 'lambdas'
    / 'auth'
    / 'pre_sign_up'
    / 'handler.py'
)

spec = importlib.util.spec_from_file_location('pre_sign_up_handler', HANDLER_PATH)
pre_sign_up_handler = importlib.util.module_from_spec(spec)
sys.modules['pre_sign_up_handler'] = pre_sign_up_handler
spec.loader.exec_module(pre_sign_up_handler)

handler = pre_sign_up_handler


class FakeConnection:
    """Fake psycopg2 connection for testing."""

    def __init__(self, rows: list[tuple] | None = None) -> None:
        self._rows = rows or []
        self._cursor_index = 0
        self.closed = False
        self.committed = False

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._rows)

    def close(self) -> None:
        self.closed = True

    def commit(self) -> None:
        self.committed = True


class FakeCursor:
    """Fake psycopg2 cursor for testing."""

    def __init__(self, rows: list[tuple]) -> None:
        self._rows = rows
        self._index = 0
        self.executed_query = None
        self.executed_params = None

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def execute(self, query: str, params: tuple | None = None) -> None:
        self.executed_query = query
        self.executed_params = params

    def fetchone(self) -> tuple | None:
        if self._index < len(self._rows):
            row = self._rows[self._index]
            self._index += 1
            return row
        return None


def make_fake_factory(rows: list[tuple] | None = None) -> callable:
    """Create a fake connection factory that returns a FakeConnection."""

    def factory() -> FakeConnection:
        return FakeConnection(rows)

    return factory


@pytest.fixture(autouse=True)
def deployed_env() -> None:
    """Set up deployed environment with DB config for all tests."""
    with patch.dict(
        os.environ,
        {
            'ENVIRONMENT': 'production',
            'DB_HOST': 'test-host',
            'DB_NAME': 'test-db',
            'DB_USER': 'test-user',
            'DB_PASSWORD': 'test-pass',  # pragma: allowlist secret
        },
        clear=True,
    ):
        handler._DB_CONFIG = None
        handler._IS_DEPLOYED = False
        handler._connection_factory = None
        yield


class TestResolveConfig:
    """Tests for the _resolve_config internal function."""

    def test_deployed_mode_when_env_not_set(self) -> None:
        """Default (no ENVIRONMENT) is deployed mode."""
        with patch.dict(os.environ, {}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            _db_config, is_deployed = handler._resolve_config()
            assert is_deployed is True

    def test_deployed_mode_when_env_production(self) -> None:
        """ENVIRONMENT=production is deployed mode."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'production'}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            _db_config, is_deployed = handler._resolve_config()
            assert is_deployed is True

    def test_local_mode_when_env_local(self) -> None:
        """ENVIRONMENT=local is local/test mode (bypass enabled)."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'local'}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            _db_config, is_deployed = handler._resolve_config()
            assert is_deployed is False

    def test_test_mode_when_env_test(self) -> None:
        """ENVIRONMENT=test is local/test mode (bypass enabled)."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'test'}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            _db_config, is_deployed = handler._resolve_config()
            assert is_deployed is False

    def test_db_config_reads_from_env(self) -> None:
        """Database config is read from environment variables."""
        env = {
            'DB_HOST': 'test-host',
            'DB_PORT': '5433',
            'DB_NAME': 'test-db',
            'DB_USER': 'test-user',
            'DB_PASSWORD': 'test-pass',  # pragma: allowlist secret
            'DB_SSL_MODE': 'verify-full',
        }
        with patch.dict(os.environ, env, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            db_config, _ = handler._resolve_config()
            assert db_config['host'] == 'test-host'
            assert db_config['port'] == '5433'
            assert db_config['name'] == 'test-db'
            assert db_config['user'] == 'test-user'
            assert db_config['password'] == 'test-pass'
            assert db_config['sslmode'] == 'verify-full'


class TestValidateInvitationCode:
    """Tests for validate_invitation_code function."""

    def test_valid_invitation_code_returns_true_and_company_id(self) -> None:
        """Valid invitation code returns (True, company_id)."""
        company_id = 'company-123'
        user_id = 'user-456'
        email = 'user@example.com'
        invitation_code = 'valid-code-123'
        expires_at = datetime.now(UTC) + timedelta(days=1)

        rows = [(user_id, company_id, email, invitation_code, expires_at)]
        factory = make_fake_factory(rows)

        is_valid, returned_company_id = handler.validate_invitation_code(
            email, invitation_code, connection_factory=factory
        )

        assert is_valid is True
        assert returned_company_id == company_id

    def test_invalid_code_returns_false(self) -> None:
        """Non-matching invitation code returns (False, None)."""
        email = 'user@example.com'
        invitation_code = 'wrong-code'

        rows = [
            (
                'user-456',
                'company-123',
                email,
                'correct-code',
                datetime.now(UTC) + timedelta(days=1),
            )
        ]
        factory = make_fake_factory(rows)

        is_valid, company_id = handler.validate_invitation_code(
            email, invitation_code, connection_factory=factory
        )

        assert is_valid is False
        assert company_id is None

    def test_expired_code_returns_false(self) -> None:
        """Expired invitation code returns (False, None)."""
        email = 'user@example.com'
        invitation_code = 'expired-code'
        expires_at = datetime.now(UTC) - timedelta(days=1)

        rows = [('user-456', 'company-123', email, invitation_code, expires_at)]
        factory = make_fake_factory(rows)

        is_valid, company_id = handler.validate_invitation_code(
            email, invitation_code, connection_factory=factory
        )

        assert is_valid is False
        assert company_id is None

    def test_email_mismatch_returns_false(self) -> None:
        """Email mismatch returns (False, None)."""
        invitation_code = 'valid-code'
        email = 'different@example.com'

        rows = [
            (
                'user-456',
                'company-123',
                'user@example.com',
                invitation_code,
                datetime.now(UTC) + timedelta(days=1),
            )
        ]
        factory = make_fake_factory(rows)

        is_valid, company_id = handler.validate_invitation_code(
            email, invitation_code, connection_factory=factory
        )

        assert is_valid is False
        assert company_id is None

    def test_no_row_found_returns_false(self) -> None:
        """No user found with invitation code returns (False, None)."""
        factory = make_fake_factory([])

        is_valid, company_id = handler.validate_invitation_code(
            'user@example.com', 'any-code', connection_factory=factory
        )

        assert is_valid is False
        assert company_id is None

    def test_database_error_in_deployed_mode_raises(self) -> None:
        """Database error in deployed mode raises RuntimeError."""

        def failing_factory() -> FakeConnection:
            raise Psycopg2Error('connection failed')

        with pytest.raises(RuntimeError, match='Database error during invitation validation'):
            handler.validate_invitation_code(
                'user@example.com', 'code', connection_factory=failing_factory
            )

    def test_database_error_in_local_mode_returns_false(self) -> None:
        """Database error in local mode (with DB config) returns (False, None) without raising."""

        def failing_factory() -> FakeConnection:
            raise Psycopg2Error('connection failed')

        env = {
            'ENVIRONMENT': 'local',
            'DB_HOST': 'test-host',
            'DB_NAME': 'test-db',
            'DB_USER': 'test-user',
            'DB_PASSWORD': 'test-pass',
        }
        with patch.dict(os.environ, env, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            handler._connection_factory = None

            is_valid, company_id = handler.validate_invitation_code(
                'user@example.com', 'code', connection_factory=failing_factory
            )

            assert is_valid is False
            assert company_id is None

    def test_missing_config_in_deployed_mode_raises(self) -> None:
        """Missing database config in deployed mode raises RuntimeError."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'production'}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            handler._connection_factory = None

            with pytest.raises(
                RuntimeError, match='Missing database configuration in deployed environment'
            ):
                handler.validate_invitation_code('user@example.com', 'code')

    def test_missing_config_in_local_mode_allows_bypass(self) -> None:
        """Missing database config in local mode allows bypass (returns True)."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'local'}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            handler._connection_factory = None

            is_valid, company_id = handler.validate_invitation_code('user@example.com', 'code')

            assert is_valid is True
            assert company_id is None


class TestHandler:
    """Tests for the main handler function."""

    def base_event(self, trigger_source: str = 'PreSignUp_SignUp') -> dict[str, Any]:
        """Create a base event for testing."""
        return {
            'version': '1',
            'triggerSource': trigger_source,
            'region': 'us-east-1',
            'userPoolId': 'us-east-1_test',
            'userName': 'test-user-id',
            'callerContext': {},
            'request': {
                'userAttributes': {
                    'email': 'user@example.com',
                },
                'validationData': {},
            },
            'response': {},
        }

    def test_admin_create_user_bypasses_invitation(self) -> None:
        """AdminCreateUser trigger source allows sign-up without invitation code."""
        event = self.base_event('PreSignUp_AdminCreateUser')

        result = handler.handler(event, None)

        assert result['response']['autoConfirmUser'] is True
        assert result['response']['autoVerifyEmail'] is True

    def test_admin_create_user_with_invitation_still_allowed(self) -> None:
        """AdminCreateUser trigger source allows sign-up even with invitation code."""
        event = self.base_event('PreSignUp_AdminCreateUser')
        event['request']['userAttributes']['custom:invitation_code'] = 'some-code'

        result = handler.handler(event, None)

        assert result['response']['autoConfirmUser'] is True
        assert result['response']['autoVerifyEmail'] is True

    def test_self_service_signup_requires_invitation_code(self) -> None:
        """Self-service sign-up without invitation code raises InvitationValidationError."""
        event = self.base_event('PreSignUp_SignUp')

        with pytest.raises(
            handler.InvitationValidationError, match='Invalid or missing invitation code'
        ):
            handler.handler(event, None)

    def test_self_service_signup_with_invalid_code_raises(self) -> None:
        """Self-service sign-up with invalid code raises InvitationValidationError."""
        event = self.base_event('PreSignUp_SignUp')
        event['request']['userAttributes']['custom:invitation_code'] = 'invalid-code'

        with (
            patch.object(handler, 'validate_invitation_code', return_value=(False, None)),
            pytest.raises(
                handler.InvitationValidationError, match='Invalid or expired invitation code'
            ),
        ):
            handler.handler(event, None)

    def test_self_service_signup_with_valid_code_allows(self) -> None:
        """Self-service sign-up with valid code allows (returns event)."""
        event = self.base_event('PreSignUp_SignUp')
        event['request']['userAttributes']['custom:invitation_code'] = 'valid-code'

        with patch.object(handler, 'validate_invitation_code', return_value=(True, 'company-123')):
            result = handler.handler(event, None)

        assert result['response']['autoConfirmUser'] is False
        assert result['response']['autoVerifyEmail'] is True

    def test_self_service_signup_with_validation_data(self) -> None:
        """Self-service sign-up reads invitation code from validationData."""
        event = self.base_event('PreSignUp_SignUp')
        event['request']['validationData']['invitation_code'] = 'valid-code'

        with patch.object(handler, 'validate_invitation_code', return_value=(True, 'company-123')):
            result = handler.handler(event, None)

        assert result['response']['autoConfirmUser'] is False

    def test_unknown_trigger_source_rejects(self) -> None:
        """Unknown trigger source raises InvitationValidationError."""
        event = self.base_event('PreSignUp_UnknownSource')

        with pytest.raises(handler.InvitationValidationError, match='Unsupported sign-up method'):
            handler.handler(event, None)

    def test_external_provider_rejects(self) -> None:
        """ExternalProvider trigger source rejects by default."""
        event = self.base_event('PreSignUp_ExternalProvider')

        with pytest.raises(handler.InvitationValidationError, match='Unsupported sign-up method'):
            handler.handler(event, None)

    def test_missing_email_passes_through(self) -> None:
        """Missing email lets Cognito handle it (returns event unchanged)."""
        event = self.base_event('PreSignUp_SignUp')
        event['request']['userAttributes'] = {}

        result = handler.handler(event, None)

        assert result == event


class TestFailClosedBehavior:
    """Tests for fail-closed behavior in deployed environments."""

    def test_deployed_mode_missing_config_raises_in_handler(self) -> None:
        """Handler raises when DB config missing in deployed mode."""
        event = {
            'version': '1',
            'triggerSource': 'PreSignUp_SignUp',
            'region': 'us-east-1',
            'userPoolId': 'us-east-1_test',
            'userName': 'test-user-id',
            'callerContext': {},
            'request': {
                'userAttributes': {'email': 'user@example.com', 'custom:invitation_code': 'code'},
                'validationData': {},
            },
            'response': {},
        }

        with patch.dict(os.environ, {'ENVIRONMENT': 'production'}, clear=True):
            handler._DB_CONFIG = None
            handler._IS_DEPLOYED = False
            handler._connection_factory = None

            with pytest.raises(RuntimeError, match='Missing database configuration'):
                handler.handler(event, None)


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
