"""Configuration loader for the platform CLI tool.

Loads configuration from a local .env file and uses the existing ConfigLoader
with environment variable substitution.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, cast

from dotenv import load_dotenv
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from finsight.core.config.loader import ConfigLoader

if TYPE_CHECKING:
    from pathlib import Path

    from finsight.core.config.models import Config


class PlatformCLISettings(BaseSettings):
    """Settings loaded from .env file for the platform CLI."""

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore',
        case_sensitive=False,
    )

    # Database settings (Neon/PostgreSQL) - maps to VECTOR_DB_* env vars
    VECTOR_DB_HOST: str = 'localhost'
    VECTOR_DB_PORT: int = 5432
    VECTOR_DB_NAME: str = 'finsight'
    VECTOR_DB_USER: str = 'postgres'
    VECTOR_DB_PASSWORD: SecretStr = SecretStr('')
    VECTOR_DB_SSL_MODE: str = 'require'

    # Pool settings
    VECTOR_DB_POOL_SIZE: int = 10
    VECTOR_DB_MAX_OVERFLOW: int = 5
    VECTOR_DB_POOL_TIMEOUT_SECONDS: int = 30
    VECTOR_DB_POOL_RECYCLE_SECONDS: int = 3600

    # App settings
    ENVIRONMENT: str = 'development'
    SOURCE_VIEWER_SIGNING_KEY: str = ''

    # AWS settings
    AWS_REGION: str = 'us-east-1'

    # S3 settings
    DOCUMENTS_BUCKET: str = ''
    REPORTS_BUCKET: str = ''
    BACKUPS_BUCKET: str = ''
    AWS_ENDPOINT_URL: str = ''

    # Cognito settings
    COGNITO_USER_POOL_ID: str = ''
    COGNITO_CLIENT_ID: str = ''
    COGNITO_DOMAIN: str = ''
    APP_URL: str = ''

    # DynamoDB tables
    ANSWER_CACHE_TABLE: str = ''
    ROLE_CACHE_TABLE: str = ''
    METERING_TABLE: str = ''

    # SQS queues
    INGESTION_QUEUE_URL: str = ''
    REPROCESSING_QUEUE_URL: str = ''
    REPORTS_QUEUE_URL: str = ''
    DLQ_URL: str = ''

    # OTLP
    OTLP_ENDPOINT: str = 'http://localhost:4318/v1/traces'

    # Profile email
    PROFILE_EMAIL_SOURCE_ADDRESS: str = 'noreply@example.com'


def _load_dotenv(env_file: str | Path | None) -> None:
    if env_file is not None:
        load_dotenv(dotenv_path=env_file, override=True)
    else:
        load_dotenv(override=True)


def _build_env_vars(settings: PlatformCLISettings) -> dict[str, str]:
    return {
        'VECTOR_DB_HOST': settings.VECTOR_DB_HOST,
        'VECTOR_DB_PORT': str(settings.VECTOR_DB_PORT),
        'VECTOR_DB_NAME': settings.VECTOR_DB_NAME,
        'VECTOR_DB_USER': settings.VECTOR_DB_USER,
        'VECTOR_DB_PASSWORD': settings.VECTOR_DB_PASSWORD.get_secret_value(),
        'AWS_REGION': settings.AWS_REGION,
        'DOCUMENTS_BUCKET': settings.DOCUMENTS_BUCKET,
        'REPORTS_BUCKET': settings.REPORTS_BUCKET,
        'BACKUPS_BUCKET': settings.BACKUPS_BUCKET,
        'AWS_ENDPOINT_URL': settings.AWS_ENDPOINT_URL,
        'COGNITO_USER_POOL_ID': settings.COGNITO_USER_POOL_ID,
        'COGNITO_CLIENT_ID': settings.COGNITO_CLIENT_ID,
        'COGNITO_DOMAIN': settings.COGNITO_DOMAIN,
        'APP_URL': settings.APP_URL,
        'ANSWER_CACHE_TABLE': settings.ANSWER_CACHE_TABLE,
        'ROLE_CACHE_TABLE': settings.ROLE_CACHE_TABLE,
        'METERING_TABLE': settings.METERING_TABLE,
        'INGESTION_QUEUE_URL': settings.INGESTION_QUEUE_URL,
        'REPROCESSING_QUEUE_URL': settings.REPROCESSING_QUEUE_URL,
        'REPORTS_QUEUE_URL': settings.REPORTS_QUEUE_URL,
        'DLQ_URL': settings.DLQ_URL,
        'OTLP_ENDPOINT': settings.OTLP_ENDPOINT,
        'PROFILE_EMAIL_SOURCE_ADDRESS': settings.PROFILE_EMAIL_SOURCE_ADDRESS,
        'SOURCE_VIEWER_SIGNING_KEY': settings.SOURCE_VIEWER_SIGNING_KEY,
    }


def load_platform_config(env_file: str | Path | None = None) -> Config:
    """Load Config using ConfigLoader with .env overrides.

    Existing process environment wins over PlatformCLISettings defaults so test
    runs (ENVIRONMENT=test) are not forced into development mode.
    """
    _load_dotenv(env_file)
    settings = PlatformCLISettings()

    for key, value in _build_env_vars(settings).items():
        if value and key not in os.environ:
            os.environ[key] = value

    environment = os.environ.get('ENVIRONMENT') or settings.ENVIRONMENT
    os.environ.setdefault('ENVIRONMENT', environment)
    return cast('Config', ConfigLoader().load(environment))


# Re-export for convenience
__all__ = ['PlatformCLISettings', 'load_platform_config']
