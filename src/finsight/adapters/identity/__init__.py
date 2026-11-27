"""Identity directory adapters (issue #409)."""

from __future__ import annotations

from .cognito_identity_directory import CognitoIdentityDirectory
from .development_identity_directory import DevelopmentIdentityDirectory

__all__ = ['CognitoIdentityDirectory', 'DevelopmentIdentityDirectory']
