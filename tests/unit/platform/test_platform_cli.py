"""Tests for the platform CLI commands."""

from __future__ import annotations

import importlib
from pathlib import Path

from finsight.core.config.models import Config
from finsight.platform import main, platform_audit_log
from finsight.platform.commands import create_company, list_companies
from finsight.platform.platform_cli_settings import PlatformCLISettings, load_platform_config
from finsight.platform.platform_database import (
    PlatformDatabase,
    build_platform_engine,
    build_platform_session_factory,
    platform_session,
)


class TestPlatformCLI:
    """Test the platform CLI module can be imported and basic structure."""

    def test_platform_module_imports(self) -> None:
        """Test that the platform module imports without errors."""
        platform = importlib.import_module('finsight.platform')
        assert platform.__version__ == '0.1.0'

    def test_main_module_imports(self) -> None:
        """Test that the main module imports without errors."""
        assert main.app is not None
        assert main.console is not None

    def test_config_module_imports(self) -> None:
        """Test that the config module imports without errors."""
        assert PlatformCLISettings is not None
        assert load_platform_config is not None

    def test_database_module_imports(self) -> None:
        """Test that the database module imports without errors."""
        assert build_platform_engine is not None
        assert build_platform_session_factory is not None
        assert platform_session is not None
        assert PlatformDatabase is not None

    def test_audit_module_imports(self) -> None:
        """Test that the audit module imports without errors."""
        assert platform_audit_log.PlatformAuditLog is not None
        assert platform_audit_log.build_platform_audit_log is not None

    def test_commands_import(self) -> None:
        """Test that all command modules import without errors."""
        assert list_companies.app is not None
        assert create_company.app is not None

    def test_example_env_file_exists(self) -> None:
        """Test that the example .env file exists."""
        env_example = Path(__file__).parents[3] / '.env.platform.example'
        assert env_example.exists(), f'Missing example env file at {env_example}'

    def test_example_env_file_has_required_sections(self) -> None:
        """Test that the example .env file has all required sections."""
        env_example = Path(__file__).parents[3] / '.env.platform.example'
        content = env_example.read_text()

        required_sections = [
            'VECTOR_DB_HOST',
            'VECTOR_DB_PORT',
            'VECTOR_DB_NAME',
            'VECTOR_DB_USER',
            'VECTOR_DB_PASSWORD',
            'ENVIRONMENT',
            'SOURCE_VIEWER_SIGNING_KEY',
            'AWS_REGION',
            'DOCUMENTS_BUCKET',
            'COGNITO_USER_POOL_ID',
            'METERING_TABLE',
            'ANSWER_CACHE_TABLE',
            'INGESTION_QUEUE_URL',
            'OTLP_ENDPOINT',
            'PROFILE_EMAIL_SOURCE_ADDRESS',
        ]

        for section in required_sections:
            assert section in content, f'Missing required setting: {section}'


class TestPlatformCLISettings:
    """Test the PlatformCLISettings configuration."""

    def test_default_values(self) -> None:
        """Test that default values are set correctly."""
        settings = PlatformCLISettings()
        assert settings.VECTOR_DB_HOST == 'localhost'
        assert settings.VECTOR_DB_PORT == 5432
        assert settings.ENVIRONMENT in ('development', 'test')
        assert settings.VECTOR_DB_SSL_MODE == 'require'
        assert settings.AWS_REGION == 'us-east-1'
        assert settings.PROFILE_EMAIL_SOURCE_ADDRESS == 'noreply@example.com'

    def test_load_platform_config_returns_config(self, monkeypatch: object) -> None:
        """Test that load_platform_config returns a Config object."""
        # ConfigLoader requires these in non-test envs; provide safe test values.
        monkeypatch.setenv('ENVIRONMENT', 'test')
        monkeypatch.setenv('VECTOR_DB_PASSWORD', 'test-vector-db-password')
        monkeypatch.setenv('SOURCE_VIEWER_SIGNING_KEY', 'test-source-viewer-signing-key')

        config = load_platform_config()
        assert isinstance(config, Config)
        assert config.app.environment.value == 'test'
        assert config.vector_store is not None
