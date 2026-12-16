"""S3-backed state-store adapter for pipeline step handoff (issue #513).

Each Step Functions task runs in its own Lambda invocation, so a step's
intermediate artifacts (``reader_result``, chunks, vectors, metrics) cannot
live in the workflow state: it is JSON-only and capped at 256 KB. This adapter
persists that artifact bundle under the documents bucket, keyed by
``version_id``, so steps 2..n can reload it after a cold start.

The documents bucket and region come from injected configuration
(``config.storage``); the adapter never reads environment variables directly.
"""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import json
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

import boto3  # type: ignore[import-untyped]

from finsight.domain.ports.state_store import StateStore as _StateStorePort

DEFAULT_PREFIX = '_pipeline_state/'
_CONTENT_TYPE = 'application/json'
_MISSING_CODES = frozenset(
    {
        '404',
        'NoSuchBucket',
        'NoSuchKey',
        'NotFound',
    }
)


def _first(kwargs: Mapping[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        value = kwargs.get(name)
        if value is not None:
            return value
    return default


def _resolve_config(*args: Any, **kwargs: Any) -> Any:
    for arg in args:
        if arg is None:
            continue
        if isinstance(arg, Mapping) or hasattr(arg, 'storage'):
            return arg
    for key in ('config', 'settings', 'configuration', 'app_config'):
        value = kwargs.get(key)
        if value is not None:
            return value
    for key in ('container', 'composition', 'root'):
        container = kwargs.get(key)
        if container is not None and getattr(container, 'config', None) is not None:
            return container.config
    return None


def _section(config: Any, name: str) -> Any:
    if config is None:
        return None
    if isinstance(config, Mapping):
        return config.get(name)
    return getattr(config, name, None)


def _member(section: Any, name: str, default: Any = None) -> Any:
    if section is None:
        return default
    value = section.get(name) if isinstance(section, Mapping) else getattr(section, name, None)
    return default if value is None else value


def _awaitable(value: Any) -> Any:
    return value if inspect.isawaitable(value) else None


async def _call(method: Any, /, **kwargs: Any) -> Any:
    """Call a boto3 (sync) or injected async method without blocking the loop."""
    if inspect.iscoroutinefunction(method):
        return await method(**kwargs)
    result = await asyncio.to_thread(method, **kwargs)
    if _awaitable(result) is not None:
        return await result
    return result


def _json_object_default(value: Any) -> Any:
    to_dict = getattr(value, 'to_dict', None)
    if callable(to_dict):
        return to_dict()
    model_dump = getattr(value, 'model_dump', None)
    if callable(model_dump):
        return model_dump()
    if hasattr(value, '__dict__'):
        return {k: v for k, v in vars(value).items() if not k.startswith('_')}
    raise TypeError(f'Object of type {value.__class__.__name__} is not JSON serializable')


def _json_default(value: Any) -> Any:
    """Encode domain value objects without importing them into the adapter."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, (set, frozenset)):
        return list(value)
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode('utf-8', 'replace')
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (Decimal, UUID, datetime, date)):
        return value.isoformat() if isinstance(value, (datetime, date)) else str(value)
    return _json_object_default(value)


def _is_missing(exc: BaseException) -> bool:
    if isinstance(exc, (KeyError, FileNotFoundError)):
        return True
    code = getattr(exc, 'code', None) or getattr(exc, 'Code', None)
    response = getattr(exc, 'response', None)
    if isinstance(response, Mapping):
        error = response.get('Error')
        if isinstance(error, Mapping):
            code = code or error.get('Code')
    if str(code) in _MISSING_CODES:
        return True
    text = str(exc)
    return any(
        marker in text
        for marker in ('NoSuchKey', 'Not Found', 'does not exist', 'NoSuchBucket', '(404)')
    )


def _body_text(response: Any) -> str:
    body = response.get('Body') if isinstance(response, Mapping) else response
    if body is None:
        return ''
    if hasattr(body, 'read'):
        body = body.read()
    if isinstance(body, (bytes, bytearray)):
        return bytes(body).decode('utf-8')
    return str(body)


class S3StateStore(_StateStorePort):
    """Persist pipeline artifacts as JSON objects in the documents bucket."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        config = _resolve_config(*args, **kwargs)
        storage = _section(config, 'storage')
        bucket = _first(
            kwargs,
            'bucket',
            'bucket_name',
            'state_bucket',
            'documents_bucket',
            default=None,
        )
        if bucket is None:
            bucket = _member(storage, 'documents_bucket')
        if not bucket:
            raise ValueError('S3StateStore requires a documents/state bucket')
        self.bucket = str(bucket)
        self.prefix = str(_first(kwargs, 'prefix', 'key_prefix', default=DEFAULT_PREFIX))
        self.region = _first(kwargs, 'region', 'region_name', default=None) or _member(
            storage, 'region'
        )
        self._session = _first(kwargs, 'session', 'boto3_session', default=None)
        self._client_cache = _first(
            kwargs,
            'client',
            's3_client',
            'storage_client',
            'boto3_client',
            default=None,
        )

    def _client(self) -> Any:
        if self._client_cache is not None:
            return self._client_cache
        if self._session is not None and hasattr(self._session, 'client'):
            client = self._session.client('s3', region_name=self.region)
        else:
            client = boto3.client('s3', region_name=self.region)
        self._client_cache = client
        return client

    def _key(self, key: Any) -> str:
        text = str(key).strip().strip('/')
        if not text:
            raise ValueError('state-store key is required')
        return f'{self.prefix}{text}.json'

    async def get(self, key: Any) -> Any:
        params = {'Bucket': self.bucket, 'Key': self._key(key)}
        try:
            response = await _call(self._client().get_object, **params)
        except Exception as exc:
            if _is_missing(exc):
                return None
            raise
        text = _body_text(response)
        if not text:
            return None
        return json.loads(text)

    async def set(self, key: Any, value: Any) -> Any:
        body = json.dumps(
            value,
            default=_json_default,
            separators=(',', ':'),
            sort_keys=True,
        ).encode('utf-8')
        await _call(
            self._client().put_object,
            Bucket=self.bucket,
            Key=self._key(key),
            Body=body,
            ContentType=_CONTENT_TYPE,
        )
        return value

    async def delete(self, key: Any) -> None:
        params = {'Bucket': self.bucket, 'Key': self._key(key)}
        try:
            await _call(self._client().delete_object, **params)
        except Exception as exc:
            if not _is_missing(exc):
                raise


__all__ = ['S3StateStore']
