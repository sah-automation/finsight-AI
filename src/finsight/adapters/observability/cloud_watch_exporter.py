"""CloudWatch observability exporter adapter (pilot path).

This adapter uses the same OTLP exporter code as the standard path,
but points at an AWS OTLP endpoint with routing headers. Requests to AWS
endpoints are SigV4-signed (issue #501); local collectors stay unsigned.
"""

from __future__ import annotations

import logging
from typing import Any

from finsight.adapters.telemetry import _OtelSpanExporter
from finsight.domain.ports.observability_exporter_port import ObservabilityExporterPort

from ._aws_otlp_auth import build_otlp_auth

_LOGGER = logging.getLogger(__name__)


class CloudWatchExporter(ObservabilityExporterPort):
    """CloudWatch OTLP exporter (pilot implementation).

    Uses the generic OTLP/HTTP exporter pointed at the X-Ray OTLP traces
    endpoint with ``x-aws-log-group`` and ``x-aws-log-stream`` routing headers,
    signing each request with SigV4 (service ``xray``) when the endpoint is AWS.
    """

    def __init__(  # noqa: PLR0913 - mirrors the shared exporter configuration surface
        self,
        *,
        endpoint: str,
        headers: dict[str, str] | None = None,
        sample_rate: float = 1.0,
        service_name: str = 'finsight-ai',
        timeout: float = 0.5,
        region: str | None = None,
        credentials: Any = None,
    ) -> None:
        self._endpoint = endpoint
        self._headers = dict(headers) if headers else {}
        self._sample_rate = sample_rate
        self._service_name = service_name
        self._timeout = timeout
        # AWS OTLP endpoints require SigV4; local/mock collectors stay unsigned.
        self._auth = build_otlp_auth(endpoint, region=region, credentials=credentials)

        self._exporter: _OtelSpanExporter | None = None
        self._enabled = False
        self._init_exporter()

    def _init_exporter(self) -> None:
        """Initialize the OTLP exporter with CloudWatch configuration."""
        try:
            self._exporter = _OtelSpanExporter(
                endpoint=self._endpoint,
                headers=self._headers,
                sample_rate=self._sample_rate,
                service_name=self._service_name,
                timeout=self._timeout,
                auth=self._auth,
            )
            self._enabled = getattr(self._exporter, 'enabled', False)
            if self._enabled:
                _LOGGER.info(
                    'CloudWatch OTLP exporter initialized',
                    extra={
                        'endpoint': self._endpoint,
                        'service_name': self._service_name,
                        'backend': 'cloudwatch',
                    },
                )
        except Exception as exc:  # pragma: no cover - defensive
            _LOGGER.debug('CloudWatch OTLP exporter init failed: %s', exc)
            self._enabled = False

    @property
    def backend_name(self) -> str:
        return 'cloudwatch'

    @property
    def endpoint(self) -> str:
        return self._endpoint

    @property
    def headers(self) -> dict[str, str]:
        return dict(self._headers)

    @property
    def sample_rate(self) -> float:
        return self._sample_rate

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def auth(self) -> Any:
        return self._auth

    @property
    def otel_exporter(self) -> Any:
        return getattr(self._exporter, 'exporter', None) if self._exporter else None

    @property
    def otel_provider(self) -> Any:
        return getattr(self._exporter, 'provider', None) if self._exporter else None

    @property
    def otel_processor(self) -> Any:
        return getattr(self._exporter, 'processor', None) if self._exporter else None

    @property
    def otel_tracer(self) -> Any:
        return getattr(self._exporter, 'tracer', None) if self._exporter else None

    def export_span(self, span: Any) -> None:
        """Export a span to CloudWatch Logs via OTLP."""
        if self._exporter is not None and self._enabled:
            try:
                self._exporter.export_span(span)
            except Exception as exc:  # pragma: no cover - defensive
                _LOGGER.debug('CloudWatch OTLP export failed: %s', exc)

    def flush(self) -> None:
        """Flush any buffered spans."""
        if self._exporter is not None:
            try:
                self._exporter.flush()
            except Exception as exc:  # pragma: no cover - defensive
                _LOGGER.debug('CloudWatch OTLP flush failed: %s', exc)

    def shutdown(self) -> None:
        """Shutdown the exporter and release resources."""
        if self._exporter is not None:
            try:
                self._exporter.shutdown()
            except Exception as exc:  # pragma: no cover - defensive
                _LOGGER.debug('CloudWatch OTLP shutdown failed: %s', exc)
            self._exporter = None
            self._enabled = False


__all__ = ['CloudWatchExporter']
