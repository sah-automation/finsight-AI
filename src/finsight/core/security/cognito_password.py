"""Shared generation and validation of Cognito-policy temporary passwords.

Administrator-created provider accounts receive a temporary password that must
satisfy the Cognito default password policy. Keeping the rules in one module
means onboarding and invitation flows cannot drift apart.
"""

from __future__ import annotations

import secrets

from finsight.core.errors import ValidationError

_COGNITO_MIN_PASSWORD_LENGTH = 8
_SPECIAL_CHARACTERS = '!@#$%^&*'


def generate_cognito_compliant_password(length: int = 20) -> str:
    """Generate a password that satisfies the Cognito default password policy.

    Cognito requires at least 8 characters with at least one uppercase letter,
    one lowercase letter, one number and one special character. At least one of
    each class is chosen, the remainder is filled randomly, then the result is
    shuffled so the required characters are not in a predictable position.
    """
    if length < _COGNITO_MIN_PASSWORD_LENGTH:
        raise ValueError(f'Password length must be at least {_COGNITO_MIN_PASSWORD_LENGTH}')

    lowercase = 'abcdefghijklmnopqrstuvwxyz'
    uppercase = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    digits = '0123456789'
    all_chars = lowercase + uppercase + digits + _SPECIAL_CHARACTERS

    password_chars = [
        secrets.choice(lowercase),
        secrets.choice(uppercase),
        secrets.choice(digits),
        secrets.choice(_SPECIAL_CHARACTERS),
    ]
    password_chars.extend(secrets.choice(all_chars) for _ in range(length - 4))
    secrets.SystemRandom().shuffle(password_chars)

    return ''.join(password_chars)


def validate_cognito_password(password: str) -> None:
    """Validate a password against the Cognito default password policy.

    Raises:
        ValidationError: If the password does not meet the policy requirements.
    """
    if len(password) < _COGNITO_MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f'Password must be at least {_COGNITO_MIN_PASSWORD_LENGTH} characters'
        )

    missing = []
    if not any(c.islower() for c in password):
        missing.append('lowercase letter')
    if not any(c.isupper() for c in password):
        missing.append('uppercase letter')
    if not any(c.isdigit() for c in password):
        missing.append('number')
    if not any(c in _SPECIAL_CHARACTERS for c in password):
        missing.append('special character (!@#$%^&*)')

    if missing:
        raise ValidationError(
            f'Password does not meet Cognito policy. Missing: {", ".join(missing)}'
        )


__all__ = ['generate_cognito_compliant_password', 'validate_cognito_password']
