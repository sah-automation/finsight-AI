from finsight.core.config.aws_settings import aws_client_settings


def test_aws_client_settings_includes_session_token_when_set(monkeypatch: object) -> None:
    monkeypatch.setenv('AWS_REGION', 'us-east-1')
    monkeypatch.setenv('AWS_ACCESS_KEY_ID', 'ASIAEXAMPLE')
    monkeypatch.setenv('AWS_SECRET_ACCESS_KEY', 'secret')  # pragma: allowlist secret
    monkeypatch.setenv('AWS_SESSION_TOKEN', 'session-token')  # pragma: allowlist secret

    settings = aws_client_settings()

    assert settings['region_name'] == 'us-east-1'
    assert settings['aws_access_key_id'] == 'ASIAEXAMPLE'
    assert settings['aws_secret_access_key'] == 'secret'  # pragma: allowlist secret
    assert settings['aws_session_token'] == 'session-token'  # pragma: allowlist secret


def test_aws_client_settings_omits_session_token_when_unset(monkeypatch: object) -> None:
    monkeypatch.delenv('AWS_SESSION_TOKEN', raising=False)
    monkeypatch.delenv('AWS_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('AWS_SECRET_ACCESS_KEY', raising=False)
    monkeypatch.delenv('AWS_ENDPOINT_URL', raising=False)
    monkeypatch.setenv('AWS_REGION', 'us-east-1')

    settings = aws_client_settings()

    assert settings == {'region_name': 'us-east-1'}
    assert 'aws_session_token' not in settings
