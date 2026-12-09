"""Shared configuration for auth trigger Lambdas.

Only this module reads environment variables for database configuration.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class DatabaseConfig:
    """Database connection configuration."""

    host: str
    port: int
    name: str
    user: str
    password: str
    sslmode: Literal['disable', 'allow', 'prefer', 'require', 'verify-ca', 'verify-full'] = (
        'require'
    )

    @classmethod
    def from_env(cls) -> DatabaseConfig:
        """Load configuration from environment variables.

        Raises:
            RuntimeError: If required configuration is missing.
        """
        host = os.environ.get('DB_HOST', '')
        port_str = os.environ.get('DB_PORT', '5432')
        name = os.environ.get('DB_NAME', '')
        user = os.environ.get('DB_USER', '')
        password = os.environ.get('DB_PASSWORD', '')
        sslmode = os.environ.get('DB_SSL_MODE', 'require')

        try:
            port = int(port_str)
        except ValueError:
            port = 5432

        return cls(
            host=host,
            port=port,
            name=name,
            user=user,
            password=password,
            sslmode=sslmode,  # type: ignore[arg-type]
        )

    def validate_for_deployed(self) -> None:
        """Validate that all required fields are present for deployed environments.

        Raises:
            RuntimeError: If any required field is missing.
        """
        missing = []
        if not self.host:
            missing.append('DB_HOST')
        if not self.name:
            missing.append('DB_NAME')
        if not self.user:
            missing.append('DB_USER')
        if not self.password:
            missing.append('DB_PASSWORD')
        if missing:
            raise RuntimeError(f'Missing database configuration in deployed environment: {missing}')


@dataclass(frozen=True)
class DeploymentConfig:
    """Deployment mode configuration."""

    environment: str
    is_deployed: bool

    @classmethod
    def from_env(cls) -> DeploymentConfig:
        """Load configuration from environment variables."""
        environment = os.environ.get('ENVIRONMENT', '').lower()
        is_deployed = environment not in ('local', 'test')
        return cls(environment=environment, is_deployed=is_deployed)
