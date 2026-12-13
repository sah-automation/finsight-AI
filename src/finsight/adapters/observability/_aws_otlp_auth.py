"""AWS SigV4 request signing for OTLP/HTTP exports (issue #501).

CloudWatch's native OTLP endpoints authenticate with AWS Signature Version 4.
The signing service and region are derived from the export endpoint host, so
this adapter module never reads environment variables directly (AGENTS.md
pre-flight). Credentials come from the standard botocore provider chain —
matching the remote model-gateway transport — or are injected by the
composition root/tests.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

from requests.auth import AuthBase

_LOGGER = logging.getLogger(__name__)

_AWS_HOST_SUFFIXES = ('.amazonaws.com', '.amazonaws.com.cn')
_SIGNED_SERVICES = frozenset({'xray'})
_SIGNED_HEADER_NAMES = frozenset(
    {'Authorization', 'X-Amz-Date', 'X-Amz-Security-Token', 'X-Amz-Content-Sha256'}
)


class _SigV4Auth(AuthBase):
    """Sign every OTLP request with SigV4 for the endpoint's service/region."""

    def __init__(self, *, service: str, region: str, credentials: Any = None) -> None:
        self.service = service
        self.region = region
        self._credentials = credentials

    def __call__(self, request: Any) -> Any:
        from botocore.auth import SigV4Auth  # type: ignore[import-untyped]
        from botocore.awsrequest import AWSRequest  # type: ignore[import-untyped]

        body = request.body
        if isinstance(body, str):
            body = body.encode('utf-8')
        body = body or b''
        # Sign only stable headers. Signing requests' injected headers
        # (User-Agent, Accept-Encoding, Connection, ...) lets urllib3 mutate
        # them after signing and invalidate the signature.
        headers: dict[str, str] = {
            'Content-Type': str(request.headers.get('Content-Type', 'application/x-protobuf')),
        }
        headers.update(
            {
                str(key): str(value)
                for key, value in request.headers.items()
                if key.lower().startswith('x-aws-')
            }
        )
        aws_request = AWSRequest(
            method=request.method,
            url=request.url,
            data=body,
            headers=headers,
        )
        SigV4Auth(self._resolve_credentials(), self.service, self.region).add_auth(aws_request)
        for name in _SIGNED_HEADER_NAMES:
            value = aws_request.headers.get(name)
            if value is not None:
                request.headers[name] = value
        return request

    def _resolve_credentials(self) -> Any:
        credentials = self._credentials
        if credentials is None:
            raise ValueError(
                'SigV4 signing for the OTLP export requires AWS credentials; none were provided'
            )
        # Refresh short-lived credentials on every export so rotation is picked up.
        frozen = getattr(credentials, 'get_frozen_credentials', None)
        return frozen() if callable(frozen) else credentials


def otlp_signing_target(endpoint: str, *, region: str | None = None) -> tuple[str, str] | None:
    """Return ``(service, region)`` when ``endpoint`` is an AWS OTLP endpoint."""
    host = urlsplit(str(endpoint)).hostname
    if not host or not any(host.endswith(suffix) for suffix in _AWS_HOST_SUFFIXES):
        return None
    labels = host.split('.')
    if len(labels) < 4:  # noqa: PLR2004 - service.region.amazonaws.com[.cn]
        return None
    service = labels[0].lower()
    if service not in _SIGNED_SERVICES:
        return None
    return service, region or labels[1]


def build_otlp_auth(
    endpoint: str,
    *,
    region: str | None = None,
    credentials: Any = None,
) -> Any | None:
    """Build a requests auth object for AWS OTLP endpoints, or ``None``.

    If ``endpoint`` is an AWS OTLP endpoint and ``credentials`` is ``None``,
    this function returns ``None``. The caller should either inject credentials
    from the composition root or fall back to the botocore default chain
    explicitly (not inside the auth class).
    """
    target = otlp_signing_target(endpoint, region=region)
    if target is None:
        return None
    service, resolved_region = target
    if credentials is None:
        _LOGGER.debug('OTLP endpoint %s requires SigV4 but no credentials provided', endpoint)
        return None
    _LOGGER.debug('OTLP export will be SigV4-signed for service %s', service)
    return _SigV4Auth(service=service, region=resolved_region, credentials=credentials)


__all__ = ['build_otlp_auth', 'otlp_signing_target']
