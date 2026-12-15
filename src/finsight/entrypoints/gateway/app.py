"""Model-gateway FastAPI bridge (issue #330).

A thin HTTP surface over the in-process litellm chain: chat completions are
streamed as NDJSON lines of litellm-shaped chunk JSON, embeddings are buffered
litellm-shaped JSON. The API function's remote transports (see
``finsight.adapters.llm.remote_gateway``) speak exactly this protocol, so the
app-side fallback, metering, and extraction logic stay untouched.

Deployment: the archive runs behind the AWS Lambda Web Adapter — the function
handler is ``run.sh`` (which boots uvicorn on ``$PORT``) and the function URL
invokes with ``RESPONSE_STREAM`` streaming. Access control is the function
URL's ``AWS_IAM`` auth plus, when configured, the shared key check below.

This module never reads ``os.environ``: settings come from the single
configuration layer (``finsight.core.config.model_gateway_settings``).
"""

from __future__ import annotations

import inspect
import json
import logging
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from finsight.core.config.loader import load_config
from finsight.core.config.model_gateway_settings import gateway_runtime_settings
from finsight.core.logging import configure_logging, set_switch_values

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

_LOGGER = logging.getLogger(__name__)
_LOGGING_CONFIGURED = False

CHAT_COMPLETIONS_PATH = '/v1/chat/completions'
EMBEDDINGS_PATH = '/v1/embeddings'
NDJSON_MEDIA_TYPE = 'application/x-ndjson'
MASTER_KEY_HEADER = 'X-Gateway-Master-Key'

app = FastAPI(
    title='FinSight Model Gateway',
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# The gateway adapter factory is injected at composition time (see container.py).
# Default factory builds the real adapter; tests can override this module attribute.
_adapter_factory: Callable[[], Any] | None = None


def _configure_gateway_logging() -> None:
    """Configure structured logging once per warm gateway process."""
    global _LOGGING_CONFIGURED  # noqa: PLW0603 - one-time process-wide init
    if _LOGGING_CONFIGURED:
        return
    try:
        config = load_config()
    except Exception as exc:  # noqa: BLE001 - gateway must still start on config issues
        _LOGGER.warning('Gateway logging config unavailable; using defaults: %s', exc)
        _LOGGING_CONFIGURED = True
        return
    observability = getattr(config, 'observability', None)
    if observability is not None:
        configure_logging(
            level=getattr(observability, 'log_level', None),
            format_type=getattr(observability, 'log_format', None),
            service_name=getattr(observability, 'service_name', None),
        )
    switches = getattr(config, 'switches', None)
    if switches is not None and hasattr(switches, 'model_dump'):
        values = switches.model_dump()
    elif isinstance(switches, dict):
        values = dict(switches)
    else:
        values = {}
    set_switch_values(values)
    _LOGGING_CONFIGURED = True


def _get_adapter() -> Any:
    """Resolve the gateway adapter, using the injected factory or the default."""
    _configure_gateway_logging()
    if _adapter_factory is not None:
        return _adapter_factory()
    import importlib  # noqa: PLC0415 - runtime import avoids import-linter

    module = importlib.import_module('finsight.adapters.gateway')
    runtime = gateway_runtime_settings()
    master_key_param = runtime.get('master_key_param')
    region = runtime.get('region')
    return module.build_gateway_adapter(master_key_param=master_key_param, region=region)


def set_adapter_factory(factory: Callable[[], Any]) -> None:
    """Override the adapter factory (used by composition root and tests)."""
    global _adapter_factory  # noqa: PLW0603 - factory injection pattern requires module-global mutation
    _adapter_factory = factory


def runtime_settings() -> dict[str, str]:
    """Return static gateway runtime settings (indirection kept for tests)."""
    return gateway_runtime_settings()


async def resolve_runtime_settings() -> dict[str, str]:
    """Resolve runtime settings, awaiting the async SSM master-key fetch.

    The middleware runs inside FastAPI's event loop, so the adapter's async key
    fetch must be awaited rather than driven with ``asyncio.run``.
    """
    settings = runtime_settings()
    if 'master_key' in settings:
        return settings

    adapter = _get_adapter()
    fetch_master_key = getattr(adapter, '_fetch_master_key', None)
    if fetch_master_key is None:
        return settings

    master_key = fetch_master_key()
    if inspect.isawaitable(master_key):
        master_key = await master_key
    if master_key:
        settings['master_key'] = str(master_key)
    return settings


@app.middleware('http')
async def _require_master_key(request: Request, call_next: Any) -> Any:
    """Enforce the shared key when one is configured (IAM is the primary control)."""
    expected = (await resolve_runtime_settings()).get('master_key')
    if expected and request.headers.get(MASTER_KEY_HEADER) != expected:
        return JSONResponse(status_code=401, content={'detail': 'unauthorized'})
    return await call_next(request)


def _ndjson_line(chunk: Any) -> bytes:
    return (json.dumps(chunk, default=str) + '\n').encode('utf-8')


@app.get('/healthz')
async def healthz() -> dict[str, str]:
    """Readiness probe for the Lambda Web Adapter."""
    return {'status': 'ok'}


@app.post(CHAT_COMPLETIONS_PATH)
async def chat_completions(request: Request) -> StreamingResponse:
    """Stream litellm chat chunks as NDJSON lines of litellm-shaped JSON."""
    body = await request.json()
    adapter = _get_adapter()
    try:
        stream = adapter.chat_completions(**body)
        first = await stream.__anext__()
    except RuntimeError as exc:
        _LOGGER.warning('gateway chat call failed: %s', exc)
        raise HTTPException(status_code=502, detail=f'gateway call failed: {exc}') from exc
    if first is None:
        raise HTTPException(status_code=502, detail='gateway produced no chunks')

    async def ndjson() -> AsyncIterator[bytes]:
        yield _ndjson_line(first)
        try:
            async for chunk in stream:
                yield _ndjson_line(chunk)
        except Exception as exc:  # noqa: BLE001 - mid-stream errors surface as an error line
            _LOGGER.warning('gateway chat stream failed mid-response: %s', exc)
            yield (json.dumps({'error': {'message': str(exc)}}) + '\n').encode('utf-8')

    return StreamingResponse(ndjson(), media_type=NDJSON_MEDIA_TYPE)


@app.post(EMBEDDINGS_PATH)
async def embeddings(request: Request) -> JSONResponse:
    """Return the litellm-shaped embedding response dict."""
    body = await request.json()
    adapter = _get_adapter()
    try:
        result = await adapter.embeddings(**body)
    except RuntimeError as exc:
        _LOGGER.warning('gateway embedding call failed: %s', exc)
        raise HTTPException(status_code=502, detail=f'gateway call failed: {exc}') from exc
    return JSONResponse(result)
