"""Cognito access-token verification.

Cognito access tokens are not ID tokens: they carry ``client_id`` and
``token_use="access"`` and have **no** ``aud`` claim. The verifier must accept
that shape (the API's ``/health`` smoke call sends a real access token) and
must still reject ID tokens, other clients' tokens and expired tokens.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt

from finsight.core.security import jwt_verifier

_REGION = 'us-east-1'
_USER_POOL_ID = 'us-east-1_TestPool'
_CLIENT_ID = 'test-client-id'
_ISSUER = f'https://cognito-idp.{_REGION}.amazonaws.com/{_USER_POOL_ID}'
_KID = 'test-kid'


@pytest.fixture(scope='module')
def rsa_keys() -> tuple[str, str]:
    """Return (private_pem, public_pem) as strings."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode('utf-8')
    public_pem = (
        key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode('utf-8')
    )
    return private_pem, public_pem


@pytest.fixture
def auth() -> SimpleNamespace:
    return SimpleNamespace(
        region=_REGION,
        user_pool_id=_USER_POOL_ID,
        client_id=_CLIENT_ID,
        jwks_cache_ttl_seconds=3600,
        token_verification_clock_skew_seconds=0,
    )


def _claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        'sub': 'user-sub',
        'iss': _ISSUER,
        'client_id': _CLIENT_ID,
        'token_use': 'access',
        'username': 'smoke@example.com',
        'iat': now,
        'exp': now + 300,
    }
    claims.update(overrides)
    return claims


def _token(private_pem: str, claims: dict[str, Any]) -> str:
    encoded = jwt.encode(claims, private_pem, algorithm='RS256', headers={'kid': _KID})
    return encoded if isinstance(encoded, str) else encoded.decode('utf-8')


def _verify(
    monkeypatch: pytest.MonkeyPatch,
    token: str,
    public_pem: str,
    auth: SimpleNamespace,
) -> dict[str, Any]:
    monkeypatch.setattr(
        jwt_verifier,
        '_resolve_signing_key',
        lambda _auth, _kid: public_pem,
    )
    return jwt_verifier.verify_cognito_access_token(token, auth=auth)


class TestVerifyCognitoAccessToken:
    def test_accepts_cognito_access_token_shape(
        self,
        monkeypatch: pytest.MonkeyPatch,
        rsa_keys: tuple[str, str],
        auth: SimpleNamespace,
    ) -> None:
        """Real access tokens carry client_id, not aud."""
        private_pem, public_pem = rsa_keys
        claims = _claims()
        assert 'aud' not in claims

        verified = _verify(monkeypatch, _token(private_pem, claims), public_pem, auth)

        assert verified['token_use'] == 'access'
        assert verified['client_id'] == _CLIENT_ID

    def test_rejects_id_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
        rsa_keys: tuple[str, str],
        auth: SimpleNamespace,
    ) -> None:
        private_pem, public_pem = rsa_keys
        token = _token(
            private_pem,
            _claims(token_use='id', aud=_CLIENT_ID, client_id=None),
        )

        with pytest.raises(ValueError, match='not an access token'):
            _verify(monkeypatch, token, public_pem, auth)

    def test_rejects_access_token_for_another_client(
        self,
        monkeypatch: pytest.MonkeyPatch,
        rsa_keys: tuple[str, str],
        auth: SimpleNamespace,
    ) -> None:
        private_pem, public_pem = rsa_keys
        token = _token(private_pem, _claims(client_id='some-other-client'))

        with pytest.raises(ValueError, match='client'):
            _verify(monkeypatch, token, public_pem, auth)

    def test_rejects_expired_access_token(
        self,
        monkeypatch: pytest.MonkeyPatch,
        rsa_keys: tuple[str, str],
        auth: SimpleNamespace,
    ) -> None:
        private_pem, public_pem = rsa_keys
        now = int(time.time())
        token = _token(private_pem, _claims(iat=now - 600, exp=now - 300))

        with pytest.raises(ValueError, match='expired'):
            _verify(monkeypatch, token, public_pem, auth)

    def test_rejects_wrong_issuer(
        self,
        monkeypatch: pytest.MonkeyPatch,
        rsa_keys: tuple[str, str],
        auth: SimpleNamespace,
    ) -> None:
        private_pem, public_pem = rsa_keys
        token = _token(
            private_pem,
            _claims(iss='https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Other'),
        )

        with pytest.raises(ValueError):
            _verify(monkeypatch, token, public_pem, auth)
