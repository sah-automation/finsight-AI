"""FastAPI application factory aggregating the FinSight API entrypoint routers."""

from __future__ import annotations

import logging
from typing import Any, get_args

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from finsight.composition import build_container, providers
from finsight.core.config.loader import ConfigError as LoaderConfigError
from finsight.core.config.loader import load_config
from finsight.core.config.models.chart_spec import ChartType
from finsight.core.errors import ConfigError as CoreConfigError
from finsight.core.logging import configure_logging, set_switch_values
from finsight.entrypoints.api import (
    ask,
    audit_log,
    charts,
    cost,
    current_user,
    dashboard,
    documents,
    feedback,
    kpis,
    notifications,
    profile,
    source_viewer,
    threads,
    upload,
    users,
    validate_invitation,
)
from finsight.entrypoints.api.auth_middleware import AuthMiddleware
from finsight.entrypoints.api.correlation_middleware import CorrelationMiddleware
from finsight.entrypoints.api.cost import _install_cost_openapi_schema
from finsight.entrypoints.api.readiness import build_readiness_report
from finsight.entrypoints.api.session_cleanup_middleware import SessionCleanupMiddleware


class _LoggingConfigError(CoreConfigError, LoaderConfigError, ValueError):
    """Raised when observability logging configuration is missing/invalid."""


def _initialise_logging(config: Any) -> None:
    observability = getattr(config, 'observability', None)
    if observability is None:
        raise _LoggingConfigError('Missing observability configuration')
    configure_logging(
        level=getattr(observability, 'log_level', None),
        format_type=getattr(observability, 'log_format', None),
        service_name=getattr(observability, 'service_name', None),
    )


def create_app() -> FastAPI:
    """Build the container, wire the providers, and assemble the FastAPI app."""
    config = load_config()
    _initialise_logging(config)

    container = build_container(config)
    _apply_switch_values(config)

    providers.init(container)

    app = FastAPI(
        title='FinSight AI API',
        version='0.1.0',
        description='FinSight AI backend API contract',
    )
    _install_app_wiring(app, container)
    _include_routers(app)
    _install_ask_event_schema(app)
    _install_kpi_openapi_schema(app, config)
    _install_chart_openapi_schema(app, config)
    _install_cost_openapi_schema(app, config)
    return app


def _apply_switch_values(config: Any) -> None:
    """Publish the configured switch values for runtime reads."""
    switches = getattr(config, 'switches', None)
    if switches is not None and hasattr(switches, 'model_dump'):
        values = switches.model_dump()
    elif isinstance(switches, dict):
        values = dict(switches)
    else:
        values = {}
    question_flow = getattr(config, 'question_flow', None)
    if question_flow is not None:
        values['structured_blocks_enabled'] = bool(
            getattr(question_flow, 'structured_blocks_enabled', False)
        )
    metric_norm = getattr(config, 'metric_normalization', None)
    if metric_norm is not None:
        values['metric_normalization_enabled'] = bool(getattr(metric_norm, 'enabled', True))
    set_switch_values(values)
    logging.getLogger(__name__).info('Active switch values: %s', values, extra={'switches': values})


def _install_app_wiring(app: FastAPI, container: Any) -> None:
    app.state.container = container
    app.state.tracing = getattr(container, 'tracing', None)
    # Add cleanup first so it is the innermost middleware and shares the
    # endpoint's task. BaseHTTPMiddleware runs downstream apps in a child task,
    # so a cleanup added later would remove the wrong task's session.
    app.add_middleware(
        SessionCleanupMiddleware,  # type: ignore[arg-type]
        session=getattr(container, 'session', None),
    )
    app.add_middleware(
        CorrelationMiddleware,  # type: ignore[arg-type]
        tracing=getattr(container, 'tracing', None),
        container=container,
    )
    app.add_middleware(AuthMiddleware)
    _install_root_health(app)
    _install_ready_endpoint(app)


def _install_ready_endpoint(app: FastAPI) -> None:
    """Expose a distinct readiness endpoint that probes dependencies."""

    @app.get('/ready')
    async def _root_ready(request: Request) -> JSONResponse:
        container = getattr(getattr(request, 'app', None), 'state', None)
        container = getattr(container, 'container', None) if container is not None else None
        if container is None:
            container = getattr(app.state, 'container', None)
        report = await build_readiness_report(container)
        status_code = 200 if bool(report.get('ready', False)) else 503
        return JSONResponse(report, status_code=status_code)


def _include_routers(app: FastAPI) -> None:
    """Mount the primary routers and their legacy aliases."""
    primary_routers = (
        ask.router,
        audit_log.router,
        charts.router,
        cost.router,
        dashboard.router,
        documents.router,
        feedback.router,
        kpis.router,
        notifications.router,
        profile.router,
        upload.router,
        source_viewer.router,
        current_user.router,
        threads.router,
        users.router,
        validate_invitation.router,
    )
    for router_obj in primary_routers:
        app.include_router(router_obj)

    for module in (ask, current_user, threads, feedback):
        for extra in getattr(module, 'EXTRA_ROUTERS', ()):
            app.include_router(extra)


def _install_root_health(app: FastAPI) -> None:
    """Expose a stable root-level health endpoint for external probes."""

    @app.get('/health')
    async def _root_health() -> dict[str, str]:
        return {'status': 'ok'}


def _install_ask_event_schema(app: FastAPI) -> None:
    """Register the manually referenced SSE event model with OpenAPI components."""
    base_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = base_openapi()
            components = schema.setdefault('components', {})
            schemas = components.setdefault('schemas', {})
            schemas['AskQuestionEvent'] = ask.AskQuestionEvent.model_json_schema()
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]


def _flatten_optional_query_schema(schema: dict[str, Any]) -> dict[str, Any]:
    variants = schema.get('anyOf')
    if not isinstance(variants, list):
        return schema
    concrete = next((variant for variant in variants if variant.get('type') != 'null'), None)
    if concrete is None:
        return schema
    extras = {key: value for key, value in schema.items() if key != 'anyOf'}
    return {**concrete, **extras}


def _install_kpi_openapi_schema(app: FastAPI, config: Any) -> None:
    """Publish config-derived KPI page-size bounds in the OpenAPI schema."""
    base_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema = base_openapi()
        kpi_config = getattr(config, 'kpi', None)
        if kpi_config is not None:
            parameters = schema['paths']['/kpis']['get']['parameters']
            for parameter in parameters:
                parameter['schema'] = _flatten_optional_query_schema(parameter['schema'])
                if parameter.get('name') == 'limit':
                    parameter['schema']['default'] = kpi_config.page_size_default
                    parameter['schema']['maximum'] = kpi_config.page_size_max
        return schema

    app.openapi = openapi  # type: ignore[method-assign]


def _install_chart_openapi_schema(app: FastAPI, _config: Any) -> None:
    """Publish the closed chart enums and required response fields."""

    chart_type_enum = list(get_args(ChartType))

    base_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema = base_openapi()
        operation = schema['paths']['/charts/{chart_id}']['get']
        for parameter in operation['parameters']:
            parameter['schema'] = _flatten_optional_query_schema(parameter['schema'])
            if parameter['name'] == 'chart_type':
                parameter['schema']['enum'] = chart_type_enum
        components = schema.setdefault('components', {}).setdefault('schemas', {})
        for name in ('ChartResponse', 'VarianceRow', 'ExportMetadata'):
            component = components.get(name)
            if component is not None and 'properties' in component:
                component['required'] = list(component['properties'])
        point_properties = components.get('ChartPoint', {}).get('properties', {})
        if 'change_direction' in point_properties:
            point_properties['change_direction'] = {
                'type': 'string',
                'enum': ['good', 'bad'],
                'nullable': True,
            }
        dataset_properties = components.get('ChartDataset', {}).get('properties', {})
        if 'series_type' in dataset_properties:
            dataset_properties['series_type'] = {
                'type': 'string',
                'enum': ['kpi', 'forecast', 'anomaly'],
            }
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
