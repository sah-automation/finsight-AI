"""SigV4 signing for CloudWatch's native OTLP endpoints (issue #501).

CloudWatch's OTLP endpoints authenticate with AWS Signature Version 4. The
signer must be derived from the export endpoint (service + region live in the
host) and must never read environment variables in the adapter. Local
collectors stay unsigned.
"""

from __future__ import annotations

from unittest import mock

import pytest
import requests
from botocore.credentials import Credentials

from finsight.adapters.observability import CloudWatchExporter
from finsight.adapters.observability._aws_otlp_auth import (
    _SigV4Auth,
    build_otlp_auth,
    otlp_signing_target,
)

CREDENTIALS = Credentials('test-access-key', 'test-secret-key', 'test-session-token')
XRAY_ENDPOINT = 'https://xray.us-east-1.amazonaws.com/v1/traces'
LOGS_ENDPOINT = 'https://logs.eu-west-1.amazonaws.com/v1/logs'
LOCAL_ENDPOINT = 'http://localhost:4318/v1/traces'


def _prepared_request(url: str = XRAY_ENDPOINT) -> requests.PreparedRequest:
    request = requests.Request(
        'POST',
        url,
        data=b'\x0a\x00',
        headers={'Content-Type': 'application/x-protobuf'},
    )
    return request.prepare()


@pytest.mark.parametrize(
    ('endpoint', 'expected'),
    [
        (XRAY_ENDPOINT, ('xray', 'us-east-1')),
        ('https://xray.cn-north-1.amazonaws.com.cn/v1/traces', ('xray', 'cn-north-1')),
    ],
)
def test_aws_otlp_endpoint_yields_signing_target(endpoint: str, expected: tuple[str, str]) -> None:
    assert otlp_signing_target(endpoint) == expected


def test_logs_endpoint_rejected_for_trace_export() -> None:
    """CloudWatch Logs OTLP endpoint only accepts log payloads, not traces."""
    assert otlp_signing_target(LOGS_ENDPOINT) is None


@pytest.mark.parametrize(
    'endpoint',
    [
        LOCAL_ENDPOINT,
        'https://otel.example.com/v1/traces',
        'https://logs.example.com/v1/logs',
        LOGS_ENDPOINT,
    ],
)
def test_non_aws_endpoint_is_not_signed(endpoint: str) -> None:
    assert otlp_signing_target(endpoint) is None
    assert build_otlp_auth(endpoint, credentials=CREDENTIALS) is None


def test_signed_request_carries_aws_credential_scope_and_session_token() -> None:
    auth = build_otlp_auth(XRAY_ENDPOINT, credentials=CREDENTIALS)
    assert auth is not None
    request = _prepared_request()

    auth(request)

    authorization = request.headers['Authorization']
    assert authorization.startswith('AWS4-HMAC-SHA256 Credential=test-access-key/')
    assert '/us-east-1/xray/aws4_request' in authorization
    assert request.headers['X-Amz-Security-Token'] == 'test-session-token'
    assert 'X-Amz-Date' in request.headers


def test_signing_keeps_unrelated_headers_intact() -> None:
    auth = build_otlp_auth(XRAY_ENDPOINT, credentials=CREDENTIALS)
    assert auth is not None
    request = _prepared_request()
    request.headers['User-Agent'] = 'finsight-tests'
    request.headers['x-aws-log-group'] = '/aws/lambda/finsight-dev'

    auth(request)

    assert request.headers['User-Agent'] == 'finsight-tests'
    assert request.headers['x-aws-log-group'] == '/aws/lambda/finsight-dev'
    assert request.body == b'\x0a\x00'


def test_missing_credentials_returns_none_for_aws_endpoint() -> None:
    """build_otlp_auth returns None when no credentials for AWS endpoint."""
    auth = build_otlp_auth(XRAY_ENDPOINT)
    assert auth is None


def test_missing_credentials_raises_when_auth_created_and_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If auth is created with credentials=None, calling it fails loudly."""
    # Force creation of auth with no credentials by passing them explicitly
    auth = _SigV4Auth(service='xray', region='us-east-1', credentials=None)
    with pytest.raises(ValueError, match='credentials'):
        auth(_prepared_request())


def test_cloudwatch_exporter_signs_aws_otlp_requests() -> None:
    with mock.patch('finsight.adapters.telemetry._otel.OTLPSpanExporter') as exporter_cls:
        CloudWatchExporter(
            endpoint=XRAY_ENDPOINT,
            headers={'x-aws-log-group': '/aws/lambda/finsight-dev'},
            credentials=CREDENTIALS,
        )

    session = exporter_cls.call_args.kwargs['session']
    assert session.auth is not None
    assert session.auth.service == 'xray'
    assert session.auth.region == 'us-east-1'


def test_cloudwatch_exporter_leaves_local_collector_unsigned() -> None:
    with mock.patch('finsight.adapters.telemetry._otel.OTLPSpanExporter') as exporter_cls:
        CloudWatchExporter(endpoint=LOCAL_ENDPOINT, credentials=CREDENTIALS)

    session = exporter_cls.call_args.kwargs['session']
    assert session.auth is None
