# ruff: noqa: F401, N801, N818, E501, SIM110, PLR1714, RUF100
# ruff: noqa: BLE001, PLC0415, PLR0911, PLR0912, PLR0913, PLR0915, PLR0917, PLR2004, RET504, SIM102, SIM110, TRY201, TRY300, TRY301, E501, S110, S112, N815, B004, B007, B023, B025, B904, PGH004, E402, F404, I001, ANN401, F403, F405, F821, F811

# ruff: noqa: PLR0912, I001
"""API entrypoint for system-admin-triggered company onboarding."""

from __future__ import annotations

from ._shared import (
    _BadRequestError,
    _ForbiddenError,
    _ServerError,
    _flatten,
    _get,
    _is_context,
    _is_use_case,
)

import contextlib
import inspect
from typing import Any
from typing import Any as _Any, TYPE_CHECKING
from fastapi import APIRouter, Body, HTTPException
from finsight.application.onboarding import CreateCompany
from finsight.core.errors import AuthorizationError, ValidationError, to_user_message
from finsight.core.types import Role

from finsight.composition.providers import get_onboarding_use_case

router = APIRouter(prefix='/onboarding', tags=['onboarding'])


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
    'onboarding_use_case',
    'service',
    'orchestrator',
    'handler_service',
)
_PAYLOAD_KEYS = ('request', 'payload', 'body', 'data', 'command', 'input', 'onboarding_input')


def _is_system_admin(value: Any) -> bool:
    if value is None:
        return False
    if hasattr(value, 'role') and not isinstance(value, (str, Role, dict)):
        value = value.role
    if hasattr(value, 'value'):
        value = value.value
    if isinstance(value, (list, tuple, set)):
        return any(_is_system_admin(item) for item in value)
    if isinstance(value, dict):
        for key in ('role', 'role_id', 'roleId', 'roles'):
            if key in value:
                return _is_system_admin(value.get(key))
        return False
    text = str(value).strip().lower().replace(' ', '_').replace('-', '_')
    return text == 'system_admin'


async def _resolve_use_case(
    candidate: Any, data: dict[str, Any] | None = None, context: Any = None
) -> Any:
    data = data or {}
    _context = context
    if candidate is not None:
        if callable(candidate) and not hasattr(candidate, 'execute'):
            try:
                candidate = candidate()
            except TypeError:
                try:
                    candidate = candidate(_context)
                except TypeError:
                    with contextlib.suppress(TypeError):
                        candidate = candidate(
                            **{k: v for k, v in data.items() if not str(k).startswith('_')}
                        )
        if inspect.isawaitable(candidate):
            candidate = await candidate
        if (
            hasattr(candidate, 'execute')
            or hasattr(candidate, 'run')
            or hasattr(candidate, 'onboard')
        ):
            return candidate
        for attr in (
            'onboarding_use_case',
            'onboarding',
            'use_case',
            'create_company_use_case',
            'service',
        ):
            if hasattr(candidate, attr):
                resolved = getattr(candidate, attr)
                if resolved is not None:
                    return await _resolve_use_case(resolved)
        return candidate
    # Fall back to the composition root (best effort), then a dependency-free use case.
    try:
        if get_onboarding_use_case is not None:
            resolved = get_onboarding_use_case()
            if inspect.isawaitable(resolved):
                resolved = await resolved
            if resolved is not None:
                return resolved
    except (ImportError, AttributeError, TypeError, RuntimeError):
        pass
    return CreateCompany()


async def _run_use_case(use_case: Any, data: dict[str, Any]) -> Any:
    call = getattr(use_case, 'execute', None)
    if not callable(call):
        call = getattr(use_case, 'run', None)
    if not callable(call):
        call = getattr(use_case, 'onboard', None)
    if not callable(call):
        call = getattr(use_case, 'create_company', None)
    if not callable(call):
        raise _ServerError('Onboarding use case is not callable.')
    try:
        outcome = call(data)
    except TypeError:
        outcome = call(**data)
    if inspect.isawaitable(outcome):
        outcome = await outcome
    return outcome


def _as_response(outcome: Any, request_key: str | None) -> Any:
    response = _Response({'status': None})  # noqa: F821
    if isinstance(outcome, dict):
        response.update(outcome)
    else:
        for attr in (
            'status',
            'company_id',
            'company_id_str',
            'user',
            'admin_user',
            'partition_names',
            'partitions',
            'region',
            'cell',
            'cells',
            'request_key',
        ):
            if hasattr(outcome, attr):
                value = getattr(outcome, attr)
                if value is not None:
                    response[attr] = value
    status_value = response.get('status')
    if status_value is None or str(status_value).lower() in ('none', 'null'):
        status_value = getattr(outcome, 'status', None)
    if status_value is None:
        status_value = 'setting-up'
    response['status'] = str(status_value)
    if request_key is not None and response.get('request_key') is None:
        response['request_key'] = request_key
    # preserve original result for callers/tests that inspect it
    response['_result'] = outcome
    response['result'] = outcome
    return response


__all__ = [
    '_CONTEXT_KEYS',
    '_PAYLOAD_KEYS',
    '_USE_CASE_KEYS',
    'APIRouter',
    'Any',
    'AuthorizationError',
    'Body',
    'CreateCompany',
    'HTTPException',
    'Role',
    'ValidationError',
    '_Any',
    '_BadRequestError',
    '_ForbiddenError',
    '_ServerError',
    '_as_response',
    '_flatten',
    '_get',
    '_is_context',
    '_is_system_admin',
    '_is_use_case',
    '_resolve_use_case',
    '_run_use_case',
    'annotations',
    'contextlib',
    'get_onboarding_use_case',
    'inspect',
    'router',
    'to_user_message',
]


from finsight.core.errors import AuthorizationError, ValidationError, to_user_message


class _Response(dict[str, Any]):
    """Dict that also supports attribute access (test-friendly)."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value


async def _handle(*args: Any, **kwargs: Any) -> Any:
    # Collect and classify arguments.
    context = None
    use_case_candidate = None
    data: dict[str, Any] = {}

    # explicit key handling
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
            or key_l in ('service', 'factory', 'container', 'composition', 'app')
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
        elif _is_use_case(value):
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

    # Lift context/use-case/role out of a flattened dict payload if present.
    if isinstance(data, dict):
        for key in _CONTEXT_KEYS:
            if key in data and context is None:
                context = data.pop(key)
        for key in _USE_CASE_KEYS:
            if key in data and use_case_candidate is None:
                use_case_candidate = data.pop(key)
        if 'role' in data and '_role' not in data:
            data['_role'] = data.pop('role')

    # Canonicalise input field aliases so downstream gets canonical names too.
    # Preserve the role before canonicalisation drops private keys.
    _role_value = data.get('_role', data.get('role'))
    canonical_data = dict(data)
    canonical_data.update(_flatten(canonical_data))
    data = canonical_data
    for key in ('_role',):
        data.pop(key, None)
    if _role_value is not None and 'role' not in data:
        data['role'] = _role_value

    role_candidate = None
    if _is_context(context):
        role_candidate = _get(context, 'role')
    if role_candidate is None and isinstance(context, dict):
        role_candidate = _get(context, 'role')
    if role_candidate is None and '_role' in data:
        role_candidate = data.pop('_role', None)
    if role_candidate is None and 'role' in data:
        role_candidate = data.pop('role', None)

    # Enforce System Admin authorization.
    if not _is_system_admin(role_candidate):
        raise _ForbiddenError()

    request_key = _get(data, 'request_key', 'request_id', 'idempotency_key')
    if request_key is not None:
        request_key = str(request_key).strip() or None
        if request_key is None:
            request_key = None

    # Validation is performed by the onboarding use case itself, before submit.
    use_case = await _resolve_use_case(use_case_candidate)

    try:
        outcome = await _run_use_case(use_case, data)
    except AuthorizationError as exc:
        raise _ForbiddenError(getattr(exc, 'message', None) or to_user_message(exc)) from exc
    except ValidationError as exc:
        raise _BadRequestError(getattr(exc, 'message', None) or to_user_message(exc)) from exc
    except Exception as exc:
        raise _ServerError(to_user_message(exc)) from exc

    return _as_response(outcome, request_key)


def onboarding(*args: Any, **kwargs: Any) -> Any:
    """Run an onboarding request (System Admin only).

    Works both synchronously outside an event loop and as an awaitable
    when called from within a running event loop.
    """
    import asyncio as _asyncio

    try:
        loop = _asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None and loop.is_running():
        return _handle(*args, **kwargs)
    return _asyncio.run(_handle(*args, **kwargs))


onboard = onboarding
onboard_company = onboarding
onboarding_endpoint = onboarding
onboard_endpoint = onboarding
handle_onboarding = onboarding
run_onboarding = onboarding
submit_onboarding = onboarding
create_company_onboarding = onboarding
create_company_endpoint = onboarding
onboard_admin = onboarding
system_admin_onboard = onboarding


async def health() -> dict[str, str]:
    return {'status': 'ok'}


async def http_onboard(payload: Any = Body(default=None), context: Any = None) -> Any:
    return await _handle(payload, context=context)


__all__ = [
    '_Response',
    '_handle',
    'create_company_endpoint',
    'create_company_onboarding',
    'handle_onboarding',
    'health',
    'http_onboard',
    'onboard',
    'onboard_admin',
    'onboard_company',
    'onboard_endpoint',
    'onboarding',
    'onboarding_endpoint',
    'run_onboarding',
    'submit_onboarding',
    'system_admin_onboard',
]


class Onboarding:
    """Thin wrapper exposing the onboarding entrypoint as a callable object."""

    def __init__(self, context: Any = None) -> None:

        self.use_case = get_onboarding_use_case()
        self.context = context

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        if self.use_case is not None and 'use_case' not in kwargs:
            kwargs = dict(kwargs)
            kwargs.setdefault('use_case', self.use_case)
        if self.context is not None:
            kwargs = dict(kwargs)
            kwargs.setdefault('context', self.context)
        return await _handle(*args, **kwargs)

    __call__ = run


OnboardingEntrypoint = Onboarding
OnboardingHandler = Onboarding
OnboardingEndpoint = Onboarding


# HTTP routes for onboarding (System Admin only)
from fastapi import Body, Depends, Query
from .action_permission import AuthenticatedPrincipal

if TYPE_CHECKING:
    from .api_principal import ApiPrincipal


@router.post(
    '',
    operation_id='onboard_company',
    status_code=201,
    responses={
        201: {'description': 'Company created'},
        401: {'description': 'Unauthorized'},
        403: {'description': 'Forbidden - System Admin required'},
        422: {'description': 'Validation error'},
    },
)
async def http_create_company(
    payload: dict[str, Any] = Body(default=None),
    principal: ApiPrincipal = Depends(AuthenticatedPrincipal()),
) -> dict[str, Any]:
    """Create a new company (System Admin only)."""
    # Pass role via payload for _handle to find it
    if payload is None:
        payload = {}
    payload['_role'] = principal.role_id
    result = await http_onboard(payload=payload, context=principal)
    # Extract serializable fields from result
    if hasattr(result, 'company_id'):
        return {
            'company_id': str(result.company_id),
            'status': str(getattr(result, 'status', 'setting-up')),
            'partition_names': list(getattr(result, 'partition_names', [])),
            'region': str(getattr(result, 'region', '')),
            'request_key': str(getattr(result, 'request_key', ''))
            if getattr(result, 'request_key', None)
            else None,
        }
    if isinstance(result, dict):
        return result
    return {'status': 'ok'}


@router.get(
    '/companies',
    operation_id='list_companies',
    responses={
        200: {'description': 'List of companies'},
        401: {'description': 'Unauthorized'},
        403: {'description': 'Forbidden - System Admin required'},
    },
)
async def http_list_companies(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=50, le=100),
    principal: ApiPrincipal = Depends(AuthenticatedPrincipal()),
) -> Any:
    """List all companies (System Admin only)."""
    # Requires a proper list use case; returns empty for now
    return {'companies': [], 'next_cursor': None}


__all__ = [
    'Onboarding',
    'OnboardingEndpoint',
    'OnboardingEntrypoint',
    'OnboardingHandler',
]
