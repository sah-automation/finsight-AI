"""Shared validation for identity-directory adapters (issue #409)."""

from __future__ import annotations

import hashlib
import re
import secrets

from finsight.core.errors import ValidationError

NAME_ERROR = 'Enter your name.'
EMAIL_ERROR = 'Enter a valid email address.'
CODE_ERROR = 'Enter the 6-digit code.'

_EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_CODE_PATTERN = re.compile(r'^\d{6}$')
_MAX_NAME_LENGTH = 100


def _validate_name(name: str) -> str:
    text = name.strip()
    if not text or len(text) > _MAX_NAME_LENGTH:
        raise ValidationError(NAME_ERROR)
    return text


def _validate_email(email: str) -> str:
    text = email.strip()
    if not _EMAIL_PATTERN.fullmatch(text):
        raise ValidationError(EMAIL_ERROR)
    return text


def _validate_code(code: str) -> None:
    if not _CODE_PATTERN.fullmatch(code.strip()):
        raise ValidationError(CODE_ERROR)


def _new_code() -> str:
    return f'{secrets.randbelow(1_000_000):06d}'


def _code_digest(code: str) -> str:
    """Hash a code so provider state never holds the secret in plain text."""
    return hashlib.sha256(code.encode('utf-8')).hexdigest()
