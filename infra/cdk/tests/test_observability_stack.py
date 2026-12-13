"""Synthesis tests for the observability / CloudWatch alert stack (issue #112)."""

from __future__ import annotations

import json

import aws_cdk as cdk
from aws_cdk.assertions import Template
from stacks.observability import (
    ALERT_MAPPINGS,
    ALERT_SIGNALS,
    ObservabilityStack,
)


def _template(env_name: str) -> Template:
    app = cdk.App()
    stack = ObservabilityStack(app, f'FinSight-{env_name}-Observability', env_name=env_name)
    return Template.from_stack(stack)


def test_log_group_is_managed_with_stable_logical_id() -> None:
    """The Observability log group stays managed by CloudFormation.

    It already exists in the deployed stack under ``AppLogGroup<env>``. Keeping
    that logical id and name stable is required: importing it or changing the
    id makes CloudFormation's early validation treat it as a new resource and
    fail with NAME_CONFLICT_VALIDATION (issue #508).
    """
    template = _template('dev')
    groups = template.find_resources('AWS::Logs::LogGroup')
    assert len(groups) == 1
    logical_id, resource = next(iter(groups.items()))
    assert logical_id.startswith('AppLogGroup')
    assert resource['Properties']['LogGroupName'] == '/aws/lambda/finsight-dev'
    assert resource['Properties']['RetentionInDays'] == 30  # noqa: PLR2004


def test_alarm_logical_ids_match_deployed_resources() -> None:
    """Alarm logical ids must not drift, or their names collide on deploy.

    CloudFormation rejects a change set when a new logical resource reuses the
    ``AlarmName`` of an existing resource that is being replaced
    (NAME_CONFLICT_VALIDATION, issue #508). The deployed alarms live under
    ``<Signal>Alarm``, so assert every alarm id carries one of those prefixes.
    """
    template = _template('dev')
    alarms = template.find_resources('AWS::CloudWatch::Alarm')
    expected_prefixes = {
        'FallbackModel3UsedAlarm',
        'RerankerDownAlarm',
        'EmbeddingRetriesExceededAlarm',
        'JobInRetryListAlarm',
        'RoleCacheStaleAlarm',
        'DashboardLatencyAlarm',
    }
    assert len(alarms) == 6  # noqa: PLR2004
    for logical_id in alarms:
        assert any(logical_id.startswith(prefix) for prefix in expected_prefixes), logical_id


def test_six_metric_filters_exist() -> None:
    template = _template('dev')
    filters = template.find_resources('AWS::Logs::MetricFilter')
    assert len(filters) == 6  # noqa: PLR2004


def test_six_alarms_exist() -> None:
    template = _template('dev')
    alarms = template.find_resources('AWS::CloudWatch::Alarm')
    assert len(alarms) == 6  # noqa: PLR2004


def test_alert_signals_are_declared() -> None:
    assert len(ALERT_SIGNALS) == 5  # noqa: PLR2004
    assert len(ALERT_MAPPINGS) == 5  # noqa: PLR2004


def test_filters_reference_structured_fields() -> None:
    template = _template('dev')
    patterns = [
        resource['Properties'].get('FilterPattern', '')
        for resource in template.find_resources('AWS::Logs::MetricFilter').values()
    ]
    joined = ' '.join(patterns).lower()
    for field in (
        'fallback_3_used',
        'reranker_down',
        'embedding_retries',
        'job_in_retry_list',
        'role_cache_stale_seconds',
    ):
        assert field in joined


def test_thresholds_match_config() -> None:
    template = _template('dev')
    alarms = list(template.find_resources('AWS::CloudWatch::Alarm').values())
    thresholds = {alarm['Properties']['Threshold'] for alarm in alarms}
    assert {1.0, 3.0, 7200.0, 2000.0}.issubset(thresholds)


def test_dashboard_latency_period_from_config() -> None:
    template = _template('dev')
    alarms = list(template.find_resources('AWS::CloudWatch::Alarm').values())
    dashboard_alarm = next(
        a for a in alarms if 'dashboard-latency' in a['Properties'].get('AlarmName', '')
    )
    expected_period = 300  # 5 minutes in seconds
    assert dashboard_alarm['Properties']['Period'] == expected_period


def test_no_sensitive_request_content_in_filters() -> None:
    template = _template('dev')
    joined = ' '.join(
        resource['Properties'].get('FilterPattern', '')
        for resource in template.find_resources('AWS::Logs::MetricFilter').values()
    ).lower()
    for forbidden in ('question', 'chunk', 'answer', 'signed_url', 'email', 'pii'):
        assert forbidden not in joined


def test_environment_property_from_template() -> None:
    prod = _template('prod')
    alarms = list(prod.find_resources('AWS::CloudWatch::Alarm').values())
    assert all('finsight-prod' in alarm['Properties']['AlarmName'] for alarm in alarms)


# Each signal maps to the span attribute the tracing adapter nests under
# ``span.attributes`` in the JSON log record (issue #276). CloudWatch OTLP
# ingestion emits exactly this shape, so the filters must target these paths.
_SPAN_ATTRIBUTE_PATHS = {
    'fallback_model_3_used': '$.span.attributes.fallback_3_used',
    'reranker_down': '$.span.attributes.reranker_down',
    'embedding_retries_exceeded': '$.span.attributes.embedding_retries',
    'job_in_retry_list': '$.span.attributes.job_in_retry_list',
    'role_cache_stale_seconds': '$.span.attributes.role_cache_stale_seconds',
}


def test_filters_target_real_span_attribute_paths() -> None:
    template = _template('dev')
    patterns = {
        resource['Properties']['MetricTransformations'][0]['MetricName']: resource['Properties'][
            'FilterPattern'
        ]
        for resource in template.find_resources('AWS::Logs::MetricFilter').values()
    }

    for signal, path in _SPAN_ATTRIBUTE_PATHS.items():
        assert signal in patterns, f'missing metric filter for {signal}'
        assert path in patterns[signal], f'{signal} filter does not match {path}'


def test_every_alert_signal_maps_to_a_span_attribute_path() -> None:
    assert set(_SPAN_ATTRIBUTE_PATHS) == set(ALERT_SIGNALS)


def test_otlp_routing_headers_use_documented_cloudwatch_names() -> None:
    """CloudWatch's OTLP endpoint documents x-aws-log-group / x-aws-log-stream.

    The plural ``x-aws-logs-*`` spelling is silently ignored by the endpoint,
    which is why the custom group had no streams (issue #501).
    """
    app = cdk.App()
    stack = ObservabilityStack(app, 'FinSight-dev-Observability', env_name='dev')

    headers = stack.otlp_routing_headers()
    # The log group is a managed resource, so its name resolves through a
    # CloudFormation Ref (a token at synth time) rather than a literal string.
    # Using the Ref keeps the cross-stack export the Compute stack imports.
    assert 'x-aws-log-group' in headers
    assert 'x-aws-log-stream' in headers
    assert headers['x-aws-log-stream'] == 'finsight-dev-api'
    assert isinstance(headers['x-aws-log-group'], str)
    assert headers['x-aws-log-group']


def test_spans_are_indexed_as_xray_trace_summaries() -> None:
    """X-Ray trace search/waterfall needs CloudWatch Logs indexing permission.

    Without Transaction Search, X-Ray only indexes spans from the custom log
    group when an X-Ray resource policy allows ``logs.amazonaws.com`` to
    ``PutSpansForIndexing`` (issue #501).
    """
    app = cdk.App()
    stack = ObservabilityStack(
        app,
        'FinSight-dev-Observability',
        env_name='dev',
        env=cdk.Environment(account='123456789012', region='us-east-1'),
    )
    template = Template.from_stack(stack)
    policies = template.find_resources('AWS::XRay::ResourcePolicy')
    assert len(policies) == 1

    properties = next(iter(policies.values()))['Properties']
    assert properties['PolicyName'] == 'finsight-dev-spans-indexing'
    # The policy document is a token-bearing Fn::Join, so assert on the
    # serialized template fragment rather than parsing it as JSON.
    rendered = json.dumps(properties)
    assert 'xray:PutSpansForIndexing' in rendered
    assert 'xray:GetIndexingRules' in rendered
    assert 'aws:SourceAccount' in rendered
    # The indexing statement must be scoped to this stack's log group, not '*'.
    assert 'AppLogGroup' in rendered
    assert 'logs.amazonaws.com' in rendered
