"""Unit tests for the post-confirmation Lambda handler.

Tests the handler logic with a fake database connection factory to avoid
any real database dependency. The tests cover:
- Idempotent identity linking (only writes when NULL or same)
- Never overwrites different existing identity_id
- Fail-closed behavior in deployed environments
- Explicit local/test bypass via ENVIRONMENT marker
- Missing email/sub handling
"""

from __future__ import annotations

import os
import sys

# Add shared_config to path so handler can import it
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

SHARED_CONFIG_PATH = Path(__file__).resolve().parents[5] / 'infra' / 'cdk' / 'lambdas' / 'auth'
sys.path.insert(0, str(SHARED_CONFIG_PATH))

from shared_config import DatabaseConfig, DeploymentConfig


# Mock psycopg2 before importing handler
class Psycopg2Error(Exception):
    pass


mock_psycopg2 = MagicMock()
mock_psycopg2.Error = Psycopg2Error
sys.modules['psycopg2'] = mock_psycopg2
sys.modules['psycopg2.extensions'] = MagicMock()

# Import the handler module using importlib to avoid sys.modules conflicts
import importlib.util

HANDLER_PATH = (
    Path(__file__).resolve().parents[3].parents[1]
    / 'infra'
    / 'cdk'
    / 'lambdas'
    / 'auth'
    / 'post_confirmation'
    / 'handler.py'
)

spec = importlib.util.spec_from_file_location('post_confirmation_handler', HANDLER_PATH)
post_confirmation_handler = importlib.util.module_from_spec(spec)
sys.modules['post_confirmation_handler'] = post_confirmation_handler
spec.loader.exec_module(post_confirmation_handler)

handler = post_confirmation_handler


class FakeConnection:
    """Fake psycopg2 connection for testing."""

    def __init__(self, rows: list[tuple] | None = None) -> None:
        self._rows = rows or []
        self._cursor_index = 0
        self.closed = False
        self.committed = False
        self.executed_queries: list[tuple[str, tuple]] = []

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._rows, self)

    def close(self) -> None:
        self.closed = True

    def commit(self) -> None:
        self.committed = True


class FakeCursor:
    """Fake psycopg2 cursor for testing."""

    def __init__(self, rows: list[tuple], connection: FakeConnection) -> None:
        self._rows = rows
        self._index = 0
        self._connection = connection
        self.executed_query = None
        self.executed_params = None
        self.rowcount = 0

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def execute(self, query: str, params: tuple | None = None) -> None:
        self.executed_query = query
        self.executed_params = params
        self._connection.executed_queries.append((query, params))
        # Simulate rowcount for UPDATE queries
        if query.strip().upper().startswith('UPDATE'):
            self.rowcount = 1
        else:
            self.rowcount = len(self._rows)

    def fetchone(self) -> tuple | None:
        if self._index < len(self._rows):
            row = self._rows[self._index]
            self._index += 1
            return row
        return None

    def fetchall(self) -> list[tuple]:
        rows = self._rows[self._index :]
        self._index = len(self._rows)
        return rows


class TrackingFactory:
    """Factory that tracks the created connection."""

    def __init__(self, rows: list[tuple] | None = None) -> None:
        self.rows = rows
        self.last_connection: FakeConnection | None = None
        self.connections: list[FakeConnection] = []

    def __call__(self) -> FakeConnection:
        conn = FakeConnection(self.rows)
        self.last_connection = conn
        self.connections.append(conn)
        return conn


def make_fake_factory(rows: list[tuple] | None = None) -> TrackingFactory:
    """Create a fake connection factory that returns a FakeConnection."""
    return TrackingFactory(rows)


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
        yield


class TestDeploymentConfig:
    """Tests for DeploymentConfig from shared_config."""

    def test_deployed_mode_when_env_not_set(self) -> None:
        """Default (no ENVIRONMENT) is deployed mode."""
        with patch.dict(os.environ, {}, clear=True):
            config = DeploymentConfig.from_env()
            assert config.is_deployed is True

    def test_deployed_mode_when_env_production(self) -> None:
        """ENVIRONMENT=production is deployed mode."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'production'}, clear=True):
            config = DeploymentConfig.from_env()
            assert config.is_deployed is True

    def test_local_mode_when_env_local(self) -> None:
        """ENVIRONMENT=local is local/test mode (bypass enabled)."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'local'}, clear=True):
            config = DeploymentConfig.from_env()
            assert config.is_deployed is False

    def test_test_mode_when_env_test(self) -> None:
        """ENVIRONMENT=test is local/test mode (bypass enabled)."""
        with patch.dict(os.environ, {'ENVIRONMENT': 'test'}, clear=True):
            config = DeploymentConfig.from_env()
            assert config.is_deployed is False


class TestDatabaseConfig:
    """Tests for DatabaseConfig from shared_config."""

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
            db_config = DatabaseConfig.from_env()
            assert db_config.host == 'test-host'
            assert db_config.port == 5433
            assert db_config.name == 'test-db'
            assert db_config.user == 'test-user'
            assert db_config.password == 'test-pass'
            assert db_config.sslmode == 'verify-full'

    def test_validate_for_deployed_raises_when_missing(self) -> None:
        """validate_for_deployed raises when required fields missing."""
        db_config = DatabaseConfig(
            host='', port=5432, name='', user='', password='', sslmode='require'
        )
        with pytest.raises(RuntimeError, match='Missing database configuration'):
            db_config.validate_for_deployed()


class TestClearInvitationCodeAndActivate:
    """Tests for clear_invitation_code_and_activate function."""

    def test_success_links_identity_and_activates(self) -> None:
        """Successful link returns (True, company_id) and commits."""
        email = 'user@example.com'
        cognito_sub = 'sub-123'
        user_id = 'user-456'
        company_id = 'company-789'

        # User exists with NULL identity_id
        rows = [(user_id, company_id, None, 'pending')]
        factory = make_fake_factory(rows)

        success, returned_company_id = handler.clear_invitation_code_and_activate(
            email, cognito_sub, factory, True
        )

        success, returned_company_id = handler.clear_invitation_code_and_activate(
            email, cognito_sub, factory, True
        )

        assert success is True
        assert returned_company_id == company_id

        # Verify the UPDATE query was executed
        conn = factory.last_connection
        assert conn is not None
        assert conn.committed is True
        update_queries = [
            item for item in conn.executed_queries if item[0].strip().upper().startswith('UPDATE')
        ]
        assert len(update_queries) == 1
        query, params = update_queries[0]
        assert 'identity_id' in query
        assert params[0] == cognito_sub
        assert params[1] == user_id

    def test_user_not_found_returns_false(self) -> None:
        """User not found returns (False, None)."""
        factory = make_fake_factory([])

        success, company_id = handler.clear_invitation_code_and_activate(
            'user@example.com', 'sub-123', factory, True
        )

        assert success is False
        assert company_id is None

    def test_lookup_is_scoped_to_company_when_provided(self) -> None:
        """The lookup filters by company_id when the event carries it."""
        email = 'user@example.com'
        company_id = 'company-789'
        factory = make_fake_factory([('user-456', company_id, None, 'pending')])

        success, returned_company_id = handler.clear_invitation_code_and_activate(
            email, 'sub-123', factory, True, company_id
        )

        assert success is True
        assert returned_company_id == company_id

        select_queries = [
            item
            for connection in factory.connections
            for item in connection.executed_queries
            if item[0].lstrip().upper().startswith('SELECT')
        ]
        assert len(select_queries) == 1
        query, params = select_queries[0]
        assert 'company_id = %s' in query
        assert params == (email, company_id)

    def test_ambiguous_lookup_fails_closed(self) -> None:
        """More than one matching user row raises instead of linking the wrong one."""
        factory = make_fake_factory(
            [
                ('user-1', 'company-a', None, 'pending'),
                ('user-2', 'company-b', None, 'pending'),
            ]
        )

        with pytest.raises(RuntimeError, match='Ambiguous post-confirmation lookup'):
            handler.clear_invitation_code_and_activate('user@example.com', 'sub-123', factory, True)

    def test_already_linked_to_same_identity_returns_true_idempotent(self) -> None:
        """User already linked to same cognito_sub returns (True, company_id) - idempotent."""
        email = 'user@example.com'
        cognito_sub = 'sub-123'
        user_id = 'user-456'
        company_id = 'company-789'

        # User exists with same identity_id
        rows = [(user_id, company_id, cognito_sub, 'active')]
        factory = make_fake_factory(rows)

        success, returned_company_id = handler.clear_invitation_code_and_activate(
            email, cognito_sub, factory, True
        )

        assert success is True
        assert returned_company_id == company_id

        # Verify UPDATE was still executed (idempotent)
        conn = factory.last_connection
        assert conn is not None
        assert conn.committed is True

    def test_linked_to_different_identity_returns_false_no_overwrite(self) -> None:
        """User linked to different identity_id returns (False, company_id) - no overwrite."""
        email = 'user@example.com'
        cognito_sub = 'sub-new-123'
        user_id = 'user-456'
        company_id = 'company-789'
        existing_identity = 'sub-old-456'

        # User exists with different identity_id
        rows = [(user_id, company_id, existing_identity, 'active')]
        factory = make_fake_factory(rows)

        success, returned_company_id = handler.clear_invitation_code_and_activate(
            email, cognito_sub, factory, True
        )

        assert success is False
        assert returned_company_id == company_id

        # Verify no UPDATE was executed (or at least not committed)
        conn = factory.last_connection
        assert conn is not None
        update_queries = [
            item for item in conn.executed_queries if item[0].strip().upper().startswith('UPDATE')
        ]
        assert len(update_queries) == 0

    def test_database_error_in_deployed_mode_raises(self) -> None:
        """Database error in deployed mode raises RuntimeError."""

        def failing_factory() -> FakeConnection:
            raise Psycopg2Error('connection failed')

        with pytest.raises(RuntimeError, match='Database error during post-confirmation'):
            handler.clear_invitation_code_and_activate(
                'user@example.com', 'sub-123', failing_factory, True
            )

    def test_database_error_in_local_mode_returns_false(self) -> None:
        """Database error in local mode (with DB config) returns (False, None)."""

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
            deploy_config = DeploymentConfig(environment='local', is_deployed=False)

            success, company_id = handler.clear_invitation_code_and_activate(
                'user@example.com', 'sub-123', failing_factory, deploy_config.is_deployed
            )

            assert success is False
            assert company_id is None

    def test_missing_config_in_deployed_mode_raises(self) -> None:
        """Missing database config in deployed mode raises RuntimeError."""
        with (
            patch.dict(os.environ, {'ENVIRONMENT': 'production'}, clear=True),
            pytest.raises(
                RuntimeError, match='Missing database configuration in deployed environment'
            ),
        ):
            # The handler will validate config and raise before calling factory
            def failing_factory() -> FakeConnection:
                raise Psycopg2Error('connection failed')

            handler.clear_invitation_code_and_activate(
                'user@example.com', 'sub-123', failing_factory, True
            )

    def test_missing_config_in_local_mode_allows_bypass(self) -> None:
        """Missing database config in local mode allows bypass (returns True)."""
        env = {'ENVIRONMENT': 'local'}
        with patch.dict(os.environ, env, clear=True):
            deploy_config = DeploymentConfig.from_env()

            def failing_factory() -> FakeConnection:
                raise Psycopg2Error('connection failed')

            success, company_id = handler.clear_invitation_code_and_activate(
                'user@example.com', 'sub-123', failing_factory, deploy_config.is_deployed
            )

            assert success is True
            assert company_id is None


class TestHandler:
    """Tests for the main handler function."""

    def base_event(self, trigger_source: str = 'PostConfirmation_ConfirmSignUp') -> dict[str, Any]:
        """Create a base event for testing."""
        return {
            'version': '1',
            'triggerSource': trigger_source,
            'region': 'us-east-1',
            'userPoolId': 'us-east-1_test',
            'userName': 'sub-123',
            'callerContext': {},
            'request': {
                'userAttributes': {
                    'email': 'user@example.com',
                    'sub': 'sub-123',
                },
            },
            'response': {},
        }

    def make_factory(self, rows: list[tuple] | None = None) -> callable:
        """Create a fake factory for testing."""
        return make_fake_factory(rows)

    def test_confirm_sign_up_success(self) -> None:
        """ConfirmSignUp trigger source processes successfully."""
        event = self.base_event('PostConfirmation_ConfirmSignUp')
        factory = self.make_factory([('user-456', 'company-123', None, 'pending')])

        result = handler.handler(event, None, factory=factory)

        assert result == event

    def test_does_not_log_email_or_identity_ids(self, capsys: pytest.CaptureFixture[str]) -> None:
        """The trigger must not print the email address or identity ids."""
        event = self.base_event()
        event['request']['userAttributes']['custom:company_id'] = 'company-123'
        factory = self.make_factory([('user-456', 'company-123', None, 'pending')])

        handler.handler(event, None, factory=factory)

        captured = capsys.readouterr()
        for secret in ('user@example.com', 'sub-123', 'user-456', 'company-123'):
            assert secret not in captured.out
            assert secret not in captured.err

    def test_admin_create_user_success(self) -> None:
        """AdminCreateUser trigger source processes successfully."""
        event = self.base_event('PostConfirmation_AdminCreateUser')
        factory = self.make_factory([('user-456', 'company-123', None, 'pending')])

        result = handler.handler(event, None, factory=factory)

        assert result == event

    def test_external_provider_success(self) -> None:
        """ExternalProvider trigger source processes successfully."""
        event = self.base_event('PostConfirmation_ExternalProvider')
        factory = self.make_factory([('user-456', 'company-123', None, 'pending')])

        result = handler.handler(event, None, factory=factory)

        assert result == event

    def test_missing_email_in_deployed_raises(self) -> None:
        """Missing email in deployed mode raises RuntimeError."""
        event = self.base_event()
        event['request']['userAttributes'] = {'sub': 'sub-123'}
        factory = self.make_factory()

        with pytest.raises(RuntimeError, match='Missing email in post-confirmation event'):
            handler.handler(event, None, factory=factory)

    def test_missing_email_in_local_returns_event(self) -> None:
        """Missing email in local mode returns event (fail-open for local)."""
        event = self.base_event()
        event['request']['userAttributes'] = {'sub': 'sub-123'}
        factory = self.make_factory()

        with patch.dict(os.environ, {'ENVIRONMENT': 'local'}, clear=True):
            result = handler.handler(event, None, factory=factory)
            assert result == event

    def test_missing_sub_in_deployed_raises(self) -> None:
        """Missing sub in deployed mode raises, even when userName is present.

        The pool signs in by email, so userName is an email address. Falling
        back to it would write an email-shaped identity_id.
        """
        event = self.base_event()
        event['request']['userAttributes'] = {'email': 'user@example.com'}
        event['userName'] = 'user@example.com'
        factory = self.make_factory()

        with pytest.raises(RuntimeError, match='Missing Cognito sub in post-confirmation event'):
            handler.handler(event, None, factory=factory)

    def test_missing_sub_in_local_returns_event(self) -> None:
        """Missing sub in local mode returns event (fail-open for local)."""
        event = self.base_event()
        event['request']['userAttributes'] = {'email': 'user@example.com'}
        event['userName'] = ''
        factory = self.make_factory()

        with patch.dict(os.environ, {'ENVIRONMENT': 'local'}, clear=True):
            result = handler.handler(event, None, factory=factory)
            assert result == event

    def test_link_failure_in_deployed_raises(self) -> None:
        """Link failure in deployed mode raises RuntimeError."""
        event = self.base_event()
        # User with different identity_id - will fail to link
        factory = self.make_factory([('user-456', 'company-123', 'different-sub', 'active')])

        with pytest.raises(
            RuntimeError, match='Failed to link identity for post-confirmation user'
        ):
            handler.handler(event, None, factory=factory)

    def test_link_failure_in_local_returns_event(self) -> None:
        """Link failure in local mode returns event."""
        event = self.base_event()
        # User with different identity_id - will fail to link
        factory = self.make_factory([('user-456', 'company-123', 'different-sub', 'active')])

        with patch.dict(os.environ, {'ENVIRONMENT': 'local'}, clear=True):
            result = handler.handler(event, None, factory=factory)
            assert result == event

    def test_uses_cognito_sub_from_user_attributes(self) -> None:
        """Handler uses sub from userAttributes, not userName."""
        event = self.base_event()
        event['request']['userAttributes']['sub'] = 'sub-from-attrs'
        event['userName'] = 'sub-from-username'
        factory = self.make_factory([('user-456', 'company-123', None, 'pending')])

        with patch.object(
            handler, 'clear_invitation_code_and_activate', return_value=(True, 'company-123')
        ) as mock_func:
            handler.handler(event, None, factory=factory)

            mock_func.assert_called_once()
            args, _ = mock_func.call_args
            assert args[1] == 'sub-from-attrs'

    def test_passes_company_attribute_to_scoped_lookup(self) -> None:
        """The handler forwards custom:company_id so the lookup is company-scoped."""
        event = self.base_event()
        event['request']['userAttributes']['custom:company_id'] = 'company-123'
        factory = self.make_factory([('user-456', 'company-123', None, 'pending')])

        with patch.object(
            handler, 'clear_invitation_code_and_activate', return_value=(True, 'company-123')
        ) as mock_func:
            handler.handler(event, None, factory=factory)

            mock_func.assert_called_once()
            args, _ = mock_func.call_args
            assert args[4] == 'company-123'


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
