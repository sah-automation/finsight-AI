# ruff: noqa: F401, N801, N818, E501, SIM110, PLR1714, RUF100
# ruff: noqa: BLE001, PLC0415, PLR0911, PLR0912, PLR0915, PLR2004, TRY201, TRY301, S110, S112, B004, B904, E402, I001, F811

# ruff: noqa: BLE001, B004, I001
"""API entrypoint for source viewer backend (Slice 6.7).

Exposes two canonical authenticated endpoints:

- ``GET /documents/{document_id}/citations/{citation_id}/source``
- ``GET /documents/{document_id}/citations/{citation_id}/source/original``

All unavailable / unauthorized / tampered / temporary-storage states collapse to a
single ``404`` response with body ``{"status": "not_available"}``.
"""

from __future__ import annotations

from ._shared import (
    _BadRequestError,
    _ForbiddenError,
    _NotFoundError,
    _ServerError,
    _await,
    _flatten,
    _get,
    _is_context,
    _is_use_case,
)

import contextlib
import inspect
from typing import Any, TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Request

if TYPE_CHECKING:
    from collections.abc import Mapping
from fastapi.responses import JSONResponse

from .action_permission import (
    ActionPermission,
    AuthenticatedPrincipal,
    _scope_from_request,
    _normalize_role,
    _text,
)
from ._permissions import (
    _get_role_entry,
    _load_permissions_config,
    _extract_role_actions_and_categories,
)
from .correlation_identity import extract_identity, extract_access_scope
from .effective_identity import resolve_effective_role
from finsight.application.source_viewer import SourceViewerResult, classify_source_viewer_error
from finsight.core.logging import get_logger, get_trace_id

_LOGGER = get_logger(__name__)
from .source_viewer_response import (
    SourceViewerBusyResponse,
    SourceViewerNotAvailableResponse,
    SourceViewerOriginalResponse,
    SourceViewerResponse,
    SourceViewerServiceUnavailableResponse,
)

from .api_principal import ApiPrincipal
from finsight.core.errors import AuthorizationError, ValidationError
from finsight.core.types import Role

from finsight.composition.providers import get_source_viewer_use_case
from finsight.entrypoints.api.documents import _Response

router = APIRouter(prefix='/documents', tags=['source_viewer'])


async def _source_view_permission(request: Request) -> ApiPrincipal:
    """FastAPI dependency for source viewer that validates identity and
    builds the principal for the pipeline's AuthorizeStep.
    Returns 404 (not 403) on failure to avoid leaking the existence of cited sources.
    """
    company_raw, user_raw, role_raw = extract_identity(request)
    company_id = _text(company_raw)
    role_id = _normalize_role(role_raw)
    if company_id is None or role_id is None:
        raise HTTPException(status_code=404, detail='Not available')
    role_id = await resolve_effective_role(_text(user_raw), role_id) or role_id

    entry = _get_role_entry(role_id, _load_permissions_config())
    role_actions_raw, categories_raw = _extract_role_actions_and_categories(entry)
    role_actions = tuple(str(action) for action in role_actions_raw)

    category_permissions = {
        str(category): tuple(str(action) for action in actions)
        for category, actions in categories_raw.items()
    }
    scope = _resolve_source_view_scope(request, category_permissions)
    return ApiPrincipal(
        company_id=company_id,
        user_id=_text(user_raw),
        role_id=role_id,
        access_scope=scope,
        role_actions=role_actions,
        category_permissions=category_permissions,
    )


def _resolve_source_view_scope(
    request: Request,
    category_permissions: Mapping[str, tuple[str, ...]],
) -> tuple[str, ...]:
    readable = tuple(
        category for category, actions in category_permissions.items() if 'read' in actions
    )
    declared = _scope_from_request(request)
    if declared is None:
        declared = extract_access_scope(request)
    if declared is None:
        return readable
    return tuple(category for category in readable if category in set(declared))


source_view_dependency = _source_view_permission


_CONTEXT_KEYS = (
    'request_context',
    'context',
    'ctx',
    'user_context',
    'auth_context',
    'security_context',
    'current_user',
    'principal',
    'identity',
    'user',
)
_USE_CASE_KEYS = (
    'use_case',
    'source_viewer_use_case',
    'source_viewer',
    'service',
    'handler',
    'orchestrator',
    'handler_service',
    'container',
    'composition',
    'app',
    'factory',
)
_PAYLOAD_KEYS = (
    'request',
    'payload',
    'body',
    'data',
    'command',
    'input',
    'source_input',
    'citation_input',
)


def _is_repository(value: Any) -> bool:
    if value is None or isinstance(value, (str, dict, Role)):
        return False
    return any(
        callable(getattr(value, name, None))
        for name in (
            'get_document_version',
            'list_document_versions',
            'list_chunks_by_version',
            'list_document_tables',
            'generate_presigned_download_url',
        )
    )


__all__ = [
    '_CONTEXT_KEYS',
    '_PAYLOAD_KEYS',
    '_USE_CASE_KEYS',
    'APIRouter',
    'Any',
    'AuthorizationError',
    'HTTPException',
    'JSONResponse',
    'Role',
    'SourceViewerResult',
    'ValidationError',
    '_BadRequestError',
    '_ForbiddenError',
    '_NotFoundError',
    '_ServerError',
    '_await',
    '_flatten',
    '_get',
    '_is_context',
    '_is_repository',
    '_is_use_case',
    'annotations',
    'contextlib',
    'get_source_viewer_use_case',
    'inspect',
    'router',
]

# ruff: noqa: BLE001, PLC0415, PLR0911, PLR0912, PLR0915, S110, S112, B004, I001

import contextlib
import inspect
from typing import Any


async def _resolve_use_case(candidate: Any, data: dict[str, Any], context: Any) -> Any:
    if candidate is not None:
        if (
            callable(candidate)
            and not hasattr(candidate, 'execute')
            and not hasattr(candidate, 'view_original')
            and not hasattr(candidate, '__call__')
        ):
            try:
                candidate = candidate()
            except TypeError:
                try:
                    candidate = candidate(context)
                except TypeError:
                    with contextlib.suppress(TypeError):
                        candidate = candidate(
                            **{k: v for k, v in data.items() if not str(k).startswith('_')}
                        )
        if inspect.isawaitable(candidate):
            candidate = await candidate
        if _is_repository(candidate) or _is_use_case(candidate):
            return candidate
        for attr in (
            'source_viewer_use_case',
            'source_viewer',
            'use_case',
            'service',
            'handler',
            'orchestrator',
            'repository',
            'repo',
        ):
            if hasattr(candidate, attr):
                resolved = getattr(candidate, attr)
                if resolved is not None:
                    return await _resolve_use_case(resolved, data, context)
        return candidate

    # Fallback to composition.
    for getter_name in ('get_source_viewer_use_case',):
        try:
            getter = globals().get(getter_name)
            if getter is not None:
                resolved = getter(**{k: v for k, v in data.items() if not str(k).startswith('_')})
                if inspect.isawaitable(resolved):
                    resolved = await resolved
                if resolved is not None:
                    return resolved
        except Exception:
            continue
    try:
        if get_source_viewer_use_case is not None:
            resolved = get_source_viewer_use_case()
            if inspect.isawaitable(resolved):
                resolved = await resolved
            if resolved is not None:
                return resolved
    except Exception:
        pass
    # Final fallback: build from SourceViewer directly.
    try:
        from finsight.application.source_viewer import SourceViewer

        filtered = {k: v for k, v in data.items() if not str(k).startswith('_')}
        filtered.setdefault('request_context', context)
        return SourceViewer(**filtered)
    except Exception:
        return None


def _extract_context_and_data(*args: Any, **kwargs: Any) -> tuple[Any, Any, dict[str, Any]]:
    context = None
    use_case_candidate = None
    data: dict[str, Any] = {}

    working_kwargs = dict(kwargs)
    for key in list(working_kwargs):
        value = working_kwargs.pop(key)
        key_l = key.lower()
        if key_l in _CONTEXT_KEYS:
            if context is None:
                context = value
            else:
                data.update(_flatten(value))
        elif (
            key_l in _USE_CASE_KEYS
            or key_l.endswith('use_case')
            or key_l in ('service', 'factory', 'container', 'composition', 'app', 'handler')
        ):
            if use_case_candidate is None:
                use_case_candidate = value
            else:
                data.update(_flatten(value))
        elif key_l in _PAYLOAD_KEYS:
            if isinstance(value, dict):
                data.update(value)
            else:
                data.update(_flatten(value))
        elif key_l == 'config' or key_l.endswith('_config') or key_l == 'settings':
            data['config'] = value
        elif key_l == 'role':
            data['_role'] = value
        else:
            data[key] = value

    for value in args:
        if _is_context(value):
            if context is None:
                context = value
            else:
                data.update(_flatten(value))
        elif _is_repository(value) or _is_use_case(value):
            if use_case_candidate is None:
                use_case_candidate = value
            else:
                data.update(_flatten(value))
        elif isinstance(value, dict):
            data.update(value)
        else:
            flattened = _flatten(value)
            if flattened:
                data.update(flattened)
            else:
                data.setdefault('request_key', value)

    if isinstance(data, dict):
        for key in _CONTEXT_KEYS:
            if key in data and context is None:
                context = data.pop(key)
        for key in _USE_CASE_KEYS:
            if key in data and use_case_candidate is None:
                use_case_candidate = data.pop(key)
        if 'config' in data and 'config' not in data:
            pass
        if 'role' in data and '_role' not in data:
            data['_role'] = data.pop('role')
        if '_repository' in data and use_case_candidate is None:
            use_case_candidate = data.pop('_repository')

    # Preserve role
    _role_value = data.get('_role', data.get('role'))
    canonical_data = dict(data)
    canonical_data.update(_flatten(canonical_data))
    data = canonical_data
    for key in ('_role',):
        data.pop(key, None)
    if _role_value is not None and 'role' not in data:
        data['role'] = _role_value

    return context, use_case_candidate, data


def _result_status(result: Any) -> str | None:
    if isinstance(result, dict):
        value = result.get('status')
        if value is None:
            value = result.get('outcome')
        if value is None:
            value = result.get('result')
        return None if value is None else str(value)
    value = _get(result, 'status', 'outcome', 'result')
    return None if value is None else str(value)


def _result_to_dict(result: Any) -> dict[str, Any]:
    if isinstance(result, dict):
        return dict(result)
    if hasattr(result, 'to_dict') and callable(getattr(result, 'to_dict', None)):
        try:
            value = result.to_dict()
            if isinstance(value, dict):
                return dict(value)
        except Exception:
            pass
    output: dict[str, Any] = {}
    for attr in (
        'status',
        'document_id',
        'document_title',
        'title',
        'document_version',
        'version',
        'version_id',
        'page_number',
        'page',
        'content_type',
        'text',
        'table',
        'tables',
        'highlight',
        'highlights',
        'needs_review',
        'newer_version_available',
        'newer_version_id',
        'original_available',
        'original_link',
        'original_url',
        'download_url',
        'signed_original_link',
        'citation',
        'citation_locator',
        'locator',
        'company_id',
        'user_id',
        'role',
        'trace_id',
        'outcome',
        'result',
    ):
        if hasattr(result, attr):
            value = getattr(result, attr, None)
            if value is not None or attr in {'text', 'table', 'tables', 'status', 'highlights'}:
                output[attr] = value
    if not output:
        try:
            output = dict(result)
        except Exception:
            output = {'value': result}
    return output


__all__ = ['_extract_context_and_data', '_resolve_use_case', '_result_status', '_result_to_dict']

# ruff: noqa: BLE001, TRY201, I001

from typing import Any


async def _invoke_source_viewer(
    use_case: Any, original: bool, payload: dict[str, Any], context: Any
) -> Any:

    call_payload = dict(payload)

    call_payload.setdefault('request_context', context)

    call_payload.setdefault('context', context)

    call_payload.setdefault('ctx', context)

    if original:
        call_payload['_original'] = True

        call_payload['original'] = True

        call_payload['original_only'] = True

        call_payload['mint_original_link'] = True

    method_names = []

    if original:
        method_names.extend(
            [
                'view_original',
                'open_original',
                'get_original',
                'download_original',
                'fetch_original',
                'resolve_original',
                'original',
                'mint_original_link',
                'get_original_download_url',
                'original_download_url',
                'original_url',
                'get_original_url',
                'open_original_file',
                'view_original_file',
                'get_original_file',
                'download_original_file',
                'download_url',
                'mint_original',
                'create_original_link',
                'get_original_link',
                'resolve_original_download',
            ]
        )

    method_names.extend(
        [
            'execute',
            'run',
            'handle',
            '__call__',
            'view',
            'open',
            'view_source',
            'source_view',
            'resolve',
        ]
    )

    method = None

    for name in method_names:
        candidate = getattr(use_case, name, None)

        if callable(candidate):
            method = candidate

            break

    if method is None and callable(use_case):
        method = use_case

    if method is None:
        raise RuntimeError('no callable use case')

    attempts = [
        lambda m=method: m(**call_payload),
        lambda m=method: m(call_payload),
        lambda m=method: m(context, call_payload),
        lambda m=method: m(context, **call_payload),
        lambda m=method: m(),
    ]

    last_error: Exception | None = None

    for attempt in attempts:
        try:
            return await _await(attempt())  # type: ignore[no-untyped-call]

        except TypeError as exc:
            last_error = exc

            continue

        except Exception as exc:
            raise exc

    if last_error is not None:
        raise last_error

    return None


_invoke: Any = _invoke_source_viewer


__all__ = ['_invoke']

# ruff: noqa: BLE001, TRY301, B904, I001

from typing import Any
from finsight.application.source_viewer import SourceViewerResult


class _ServiceUnavailableError(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=503, detail='Temporarily unavailable.')


class _BusyError(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=429, detail="We're busy right now.")


def _error_for_kind(kind: str | None) -> HTTPException:
    if kind == 'busy':
        return _BusyError()
    if kind == 'unavailable':
        return _ServiceUnavailableError()
    return _NotFoundError()


def _classify_and_log(exc: Exception) -> str:
    """Classify a swallowed error and log it.

    The client response stays non-leaking, but the failure must be visible in
    the logs (coding standard: never swallow errors silently). Logs the error
    type, classified kind and trace id only — never response content.
    """
    kind = classify_source_viewer_error(exc)
    _LOGGER.warning(
        'source viewer request failed: error_type=%s kind=%s trace_id=%s',
        type(exc).__name__,
        kind,
        get_trace_id(),
    )
    return kind


def _error_response(exc: HTTPException) -> JSONResponse:
    if exc.status_code == 503:
        return JSONResponse(
            status_code=503, content=SourceViewerServiceUnavailableResponse().model_dump()
        )
    if exc.status_code == 429:
        return JSONResponse(status_code=429, content=SourceViewerBusyResponse().model_dump())
    return JSONResponse(status_code=404, content=SourceViewerNotAvailableResponse().model_dump())


def _available_status(status: str | None) -> bool:
    text = str(status or '').strip().lower()
    return text in {'available', 'success', 'ok'}


async def _handle(*args: Any, **kwargs: Any) -> Any:
    original = False
    for key in (
        'original',
        '_original',
        'original_only',
        'original_file',
        'mint_original',
        'download_original',
    ):
        value = kwargs.pop(key, None)
        if value:
            original = True
    if any(
        str(arg).lower() in {'original', 'original_file', 'download_original'}
        for arg in args
        if isinstance(arg, str)
    ):
        original = True
    # infer from a path-ish extra
    if kwargs.get('path') and 'original' in str(kwargs.get('path')):
        original = True

    context, use_case_candidate, data = _extract_context_and_data(*args, **kwargs)

    document_id = _get(
        data, 'document_id', 'documentId', 'doc_id', default=kwargs.get('document_id')
    )
    citation_id = _get(
        data,
        'citation_id',
        'citationId',
        'citation',
        'locator',
        'citation_locator',
        default=kwargs.get('citation_id'),
    )
    data['document_id'] = document_id
    data['citation_id'] = citation_id

    try:
        use_case = await _resolve_use_case(use_case_candidate, data, context)
        outcome = await _invoke(use_case, original, data, context)
        status = _result_status(outcome)
        result_dict = _result_to_dict(outcome) if outcome is not None else {}

        if not _available_status(status):
            raise _error_for_kind(getattr(outcome, 'error_kind', None))

        if original:
            link = _get(
                result_dict,
                'original_link',
                'original_url',
                'download_url',
                'signed_original_link',
                'signed_url',
                'url',
                'link',
                'presigned_url',
                'presigned_download_url',
            )
            if link is None and isinstance(outcome, SourceViewerResult):
                link = outcome.original_link
            if link is None:
                raise _error_for_kind(getattr(outcome, 'error_kind', None))
            payload = {
                'status': 'available',
                'original_link': link,
                'original_available': True,
                'expires_at': getattr(outcome, 'original_link_expires_at', None),
            }
            if payload['expires_at'] is None:
                payload.pop('expires_at')
            payload = SourceViewerOriginalResponse.model_validate(payload).model_dump(by_alias=True)
        else:
            payload = _result_to_dict(outcome)
            for key in (
                'original_link',
                'original_url',
                'download_url',
                'signed_original_link',
                'signed_url',
                'url',
                'link',
                'presigned_url',
                'presigned_download_url',
            ):
                payload.pop(key, None)
            payload['status'] = payload.get('status') or (status or 'available')
            payload = SourceViewerResponse.model_validate(payload).model_dump(by_alias=True)
    except HTTPException:
        raise
    except Exception as exc:
        raise _error_for_kind(_classify_and_log(exc))

    # Normalize None fields
    if payload.get('table') is None and payload.get('tables'):
        # keep first if available? Use case already decides; leave as is.
        pass

    return payload


def _raise_not_available() -> None:
    raise _NotFoundError()


def source(*args: Any, **kwargs: Any) -> Any:
    kwargs = dict(kwargs)
    kwargs.setdefault('action', 'source')
    return _handle(*args, **kwargs)


def view_source(*args: Any, **kwargs: Any) -> Any:
    return source(*args, **kwargs)


def open_source(*args: Any, **kwargs: Any) -> Any:
    return source(*args, **kwargs)


def resolve_source(*args: Any, **kwargs: Any) -> Any:
    return source(*args, **kwargs)


def get_source(*args: Any, **kwargs: Any) -> Any:
    return source(*args, **kwargs)


def source_view(*args: Any, **kwargs: Any) -> Any:
    return source(*args, **kwargs)


def citations_source(*args: Any, **kwargs: Any) -> Any:
    return source(*args, **kwargs)


def original(*args: Any, **kwargs: Any) -> Any:
    kwargs = dict(kwargs)
    kwargs['original'] = True
    return _handle(*args, **kwargs)


def source_original(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def open_original(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def view_original(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def get_original(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def original_source(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def mint_original_link(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def get_original_link(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def original_download_url(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def download_original_url(*args: Any, **kwargs: Any) -> Any:
    return original(*args, **kwargs)


def documents(*args: Any, **kwargs: Any) -> Any:
    # support action switch
    action = str(kwargs.get('action', '')).lower()
    if 'original' in action:
        return original(*args, **kwargs)
    return source(*args, **kwargs)


__all__ = [
    '_available_status',
    '_handle',
    '_invoke',
    '_raise_not_available',
    'citations_source',
    'documents',
    'download_original_url',
    'get_original',
    'get_original_link',
    'get_source',
    'mint_original_link',
    'open_original',
    'open_source',
    'original',
    'original_download_url',
    'original_source',
    'resolve_source',
    'source',
    'source_original',
    'source_view',
    'view_original',
    'view_source',
]

# ruff: noqa: BLE001, PLR2004, I001

from typing import Any
from fastapi import HTTPException
from fastapi.responses import JSONResponse


def handle_documents(*args: Any, **kwargs: Any) -> Any:
    return documents(*args, **kwargs)


def handle_source_viewer(*args: Any, **kwargs: Any) -> Any:
    return documents(*args, **kwargs)


async def http_source(
    document_id: str, citation_id: str, context: Any = None, **kwargs: Any
) -> Any:
    try:
        return await _handle(
            {'document_id': document_id, 'citation_id': citation_id},
            context=context,
            **kwargs,
        )
    except HTTPException as exc:
        return _error_response(exc)
    except Exception as exc:
        return _error_response(_error_for_kind(_classify_and_log(exc)))


async def http_original(
    document_id: str, citation_id: str, context: Any = None, **kwargs: Any
) -> Any:
    try:
        return await _handle(
            {'document_id': document_id, 'citation_id': citation_id},
            context=context,
            original=True,
            **kwargs,
        )
    except HTTPException as exc:
        return _error_response(exc)
    except Exception as exc:
        return _error_response(_error_for_kind(_classify_and_log(exc)))


def _source_viewer_context(principal: ApiPrincipal) -> dict[str, Any]:
    """Build the authenticated context handed to the source-viewer pipeline.

    Carries company scope and the role's access_scope so the pipeline's
    AuthorizeStep can enforce role-based access on the cited document's
    category without leaking another company's content.
    """
    return {
        'company_id': principal.company_id,
        'role': principal.role_id,
        'user_id': principal.user_id,
        'access_scope': list(principal.access_scope),
        'permissions': {
            str(category): list(actions)
            for category, actions in principal.category_permissions.items()
        },
    }


@router.get(
    '/{document_id}/citations/{citation_id}/source',
    operation_id='get_source_viewer',
    response_model=SourceViewerResponse,
    responses={
        404: {'model': SourceViewerNotAvailableResponse},
        429: {'model': SourceViewerBusyResponse},
        503: {'model': SourceViewerServiceUnavailableResponse},
    },
)
async def get_source_viewer(
    document_id: str,
    citation_id: str,
    principal: ApiPrincipal = Depends(source_view_dependency),
) -> Any:
    """Return the cited source content for a document version.

    Enforces company scope and the role's access_scope on the document
    category through the source-viewer pipeline. Unavailable or unauthorized
    citations collapse to a single non-leaking ``not_available`` response.

    Requires ``kpi_view`` role action (for KPI-backed sources); document
    content access is further filtered by the pipeline's AuthorizeStep
    against the cited document's category and the role's access_scope.
    """
    return await http_source(
        document_id,
        citation_id,
        context=_source_viewer_context(principal),
    )


@router.get(
    '/{document_id}/citations/{citation_id}/source/original',
    operation_id='get_source_viewer_original',
    response_model=SourceViewerOriginalResponse,
    responses={
        404: {'model': SourceViewerNotAvailableResponse},
        429: {'model': SourceViewerBusyResponse},
        503: {'model': SourceViewerServiceUnavailableResponse},
    },
)
async def get_source_viewer_original(
    document_id: str,
    citation_id: str,
    principal: ApiPrincipal = Depends(AuthenticatedPrincipal()),
) -> Any:
    """Return a signed link to open the full original document.

    Only available when the API grants ``view_original`` for the cited
    document's category (``original_available``); otherwise the same
    non-leaking ``not_available`` screen is returned.

    The ``view_original`` category action is enforced by the pipeline's
    AuthorizeStep against the cited document's category.
    """
    return await http_original(
        document_id,
        citation_id,
        context=_source_viewer_context(principal),
    )


__all__ = [
    'get_source_viewer',
    'get_source_viewer_original',
    'handle_documents',
    'handle_source_viewer',
    'http_original',
    'http_source',
]


class SourceViewer:
    """Thin wrapper exposing the source viewer entrypoint as a callable object."""

    def __init__(self, context: Any = None, **deps: Any) -> None:

        self.use_case = get_source_viewer_use_case()
        self.context = context
        self.deps = deps

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        if (
            self.use_case is not None
            and 'use_case' not in kwargs
            and 'source_viewer_use_case' not in kwargs
        ):
            kwargs = dict(kwargs)
            kwargs.setdefault('use_case', self.use_case)
            kwargs.setdefault('source_viewer_use_case', self.use_case)
        if self.context is not None:
            kwargs = dict(kwargs)
            kwargs.setdefault('context', self.context)
        kwargs.update(self.deps)
        return await _handle(*args, **kwargs)

    __call__ = run


SourceViewerEntrypoint = SourceViewer
SourceViewerHandler = SourceViewer
SourceViewerEndpoint = SourceViewer


__all__ = [
    'SourceViewer',
    'SourceViewerEndpoint',
    'SourceViewerEntrypoint',
    'SourceViewerHandler',
]
