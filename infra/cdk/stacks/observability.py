"""CDK stack: observability, structured CloudWatch log group, and alert mappings.

Exposes one log group for the application runtime and a CloudWatch alarm per
degradation signal. Alarms are driven by metric filters over the structured
JSON fields emitted by tracing and metering; they never inspect free-form
request text, answers, PII, or signed URLs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from aws_cdk import Duration, RemovalPolicy, Stack
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_logs as logs
from aws_cdk import aws_xray as xray
from constructs import Construct

__all__ = [
    'ALERT_MAPPINGS',
    'ALERT_NAMES',
    'ALERT_SIGNALS',
    'CLOUDWATCH_ALERTS',
    'REQUIRED_ALERT_SIGNALS',
    'ObservabilityStack',
]

# Deterministic log group name patterns (issue #497).
# The API Lambda writes structured span JSON records to its default log group.
_API_LOG_GROUP_PATTERN = '/aws/lambda/finsight-{env}-api'
# The custom Observability log group receives OTLP spans from the runtime via
# the X-Ray OTLP traces endpoint (issue #501). Not used by current metric
# filters.
_OBSERVABILITY_LOG_GROUP_PATTERN = '/aws/lambda/finsight-{env}'

# The five degradation signals requiring operator visibility. Names match the
# structured fields already emitted by tracing/metering and the alert switches
# in ``config/*.yaml``.
ALERT_SIGNALS: tuple[str, ...] = (
    'fallback_model_3_used',
    'reranker_down',
    'embedding_retries_exceeded',
    'job_in_retry_list',
    'role_cache_stale_seconds',
)
REQUIRED_ALERT_SIGNALS = ALERT_SIGNALS
ALERT_NAMES = ALERT_SIGNALS
CLOUDWATCH_ALERTS = ALERT_SIGNALS

# Mapping of alert signal -> (structured log field, threshold key, default).
_ALERT_DEFAULTS: dict[str, dict[str, Any]] = {
    'fallback_model_3_used': {
        'log_field': 'fallback_3_used',
        'threshold': 1,
        'comparison': 'boolean',
        'metric_value': '1',
    },
    'reranker_down': {
        'log_field': 'alert',
        'threshold': 1,
        'comparison': 'string',
        'metric_value': '1',
        'match_value': 'reranker_down',
    },
    'embedding_retries_exceeded': {
        'log_field': 'embedding_retries',
        'threshold': 3,
        'comparison': 'number',
        'metric_value': '$.embedding_retries',
    },
    'job_in_retry_list': {
        'log_field': 'job_in_retry_list',
        'threshold': 1,
        'comparison': 'boolean',
        'metric_value': '1',
    },
    'role_cache_stale_seconds': {
        'log_field': 'role_cache_stale_seconds',
        'threshold': 7200,
        'comparison': 'number',
        'metric_value': '$.role_cache_stale_seconds',
    },
}

ALERT_MAPPINGS: dict[str, dict[str, Any]] = _ALERT_DEFAULTS


def _load_alert_thresholds(env_name: str) -> dict[str, Any]:
    """Load alert thresholds from application config when available."""

    thresholds = {
        'fallback_model_3_used': 1,
        'reranker_down': 1,
        'embedding_retries_exceeded': 3,
        'job_in_retry_list': 1,
        'role_cache_stale_seconds': 7200,
        'dashboard_latency_ms': 2000,
        'dashboard_latency_period_seconds': 300,
    }

    # Application config is optional for synthesis; fall back to the defaults
    # above when it cannot be located or parsed.
    candidates = [
        Path(__file__).resolve().parents[3] / 'config' / f'{env_name}.yaml',
        Path.cwd().parents[1] / 'config' / f'{env_name}.yaml',
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        data = yaml.safe_load(candidate.read_text(encoding='utf-8')) or {}
        alerts = (data.get('observability') or {}).get('alerts') if isinstance(data, dict) else None
        if not isinstance(alerts, dict):
            continue
        if isinstance(alerts.get('fallback_model_3_used'), bool):
            thresholds['fallback_model_3_used'] = 1 if alerts['fallback_model_3_used'] else 0
        if isinstance(alerts.get('reranker_down'), bool):
            thresholds['reranker_down'] = 1 if alerts['reranker_down'] else 0
        if isinstance(alerts.get('embedding_retries_exceeded'), int):
            thresholds['embedding_retries_exceeded'] = alerts['embedding_retries_exceeded']
        if isinstance(alerts.get('job_in_retry_list'), bool):
            thresholds['job_in_retry_list'] = 1 if alerts['job_in_retry_list'] else 0
        if isinstance(alerts.get('role_cache_stale_seconds'), int):
            thresholds['role_cache_stale_seconds'] = alerts['role_cache_stale_seconds']
        if isinstance(alerts.get('dashboard_latency_ms'), int):
            thresholds['dashboard_latency_ms'] = alerts['dashboard_latency_ms']
        if isinstance(alerts.get('dashboard_latency_period_seconds'), int):
            thresholds['dashboard_latency_period_seconds'] = alerts[
                'dashboard_latency_period_seconds'
            ]
    return thresholds


class ObservabilityStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, env_name: str, **kwargs: object
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.env_name = env_name

        # Custom Observability log group — receives OTLP spans through the
        # X-Ray OTLP traces endpoint with x-aws-log-group headers (issue #501).
        # Not used by current metric filters.
        #
        # This group is managed by CloudFormation so OTLP routing headers and the
        # X-Ray resource policy always have a real destination. It was already
        # created by this stack under the same logical id, so keep that id and
        # name stable: changing them makes CloudFormation's
        # AWS::EarlyValidation::ResourceExistenceCheck treat the group as a new
        # resource and fail with a name conflict. ``prod`` retains the group even
        # if the stack is deleted so historical spans survive a rollback.
        self.log_group_name = _OBSERVABILITY_LOG_GROUP_PATTERN.format(env=env_name)
        self.log_group = logs.LogGroup(
            self,
            f'AppLogGroup{env_name}',
            log_group_name=self.log_group_name,
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.RETAIN if env_name == 'prod' else RemovalPolicy.DESTROY,
        )

        # The API Lambda's log group — deterministic name based on function name.
        # This is where structured span JSON records ("tracing span emitted")
        # actually land today. All metric filters and the dashboard query this group.
        self.api_log_group = logs.LogGroup.from_log_group_name(
            self,
            f'ApiLogGroup{env_name}',
            log_group_name=_API_LOG_GROUP_PATTERN.format(env=env_name),
        )

        # Log stream the API Lambda writes OTLP spans to. CloudWatch Logs OTLP
        # ingestion requires routing headers naming both the destination log
        # group and stream; the stream is created on first PutLogEvents by the
        # Lambda execution role (scoped to this group via grant_write).
        self.log_stream_name = f'finsight-{env_name}-api'

        # Let CloudWatch Logs index a sample of the spans in this log group as
        # X-Ray trace summaries. This is the no-Transaction-Search path from
        # the X-Ray OTLP traces endpoint docs, and it is what makes the trace
        # waterfall/search work in the X-Ray console (issue #501). The
        # account-level indexing percentage (1% by default, free) is an
        # operational setting, not part of this stack.
        self._grant_xray_span_indexing(env_name)

        thresholds = _load_alert_thresholds(env_name)
        namespace = f'FinSight/{env_name}'
        period = Duration.minutes(5)

        self.metric_filters: dict[str, logs.MetricFilter] = {}
        self.alarms: dict[str, cloudwatch.Alarm] = {}

        # Define metric filter configurations:
        # (key, construct_id, filter_pattern, metric_name, metric_value, alarm_statistic)
        filter_specs = [
            (
                'fallback_model_3_used',
                'FallbackModel3UsedMetricFilter',
                ('{ ($.fallback_3_used = true) || ($.span.attributes.fallback_3_used = true) }'),
                'fallback_model_3_used',
                '1',
                'Sum',
            ),
            (
                'reranker_down',
                'RerankerDownMetricFilter',
                (
                    '{ ($.reranker_down = true) || ($.alert = "reranker_down") || '
                    '($.span.attributes.reranker_down = true) || '
                    '($.span.attributes.alert = "reranker_down") }'
                ),
                'reranker_down',
                '1',
                'Sum',
            ),
            (
                'embedding_retries_exceeded',
                'EmbeddingRetriesExceededMetricFilter',
                ('{ ($.embedding_retries >= 1) || ($.span.attributes.embedding_retries >= 1) }'),
                'embedding_retries_exceeded',
                '$.embedding_retries',
                'Sum',
            ),
            (
                'job_in_retry_list',
                'JobInRetryListMetricFilter',
                (
                    '{ ($.job_in_retry_list = true) || '
                    '($.span.attributes.job_in_retry_list = true) }'
                ),
                'job_in_retry_list',
                '1',
                'Sum',
            ),
            (
                'role_cache_stale_seconds',
                'RoleCacheStaleMetricFilter',
                (
                    '{ ($.role_cache_stale_seconds >= 1) || '
                    '($.span.attributes.role_cache_stale_seconds >= 1) }'
                ),
                'role_cache_stale_seconds',
                '$.role_cache_stale_seconds',
                'Maximum',
            ),
            (
                'dashboard_latency_ms',
                'DashboardLatencyMetricFilter',
                (
                    '{ ($.span.name = "http_request") && '
                    '(( $.span.attributes.route = "/kpis" ) || '
                    '( $.span.attributes.route = "/charts/*" ) || '
                    '( $.span.attributes.route = "/dashboard/*" )) }'
                ),
                'dashboard_latency_ms',
                '$.span.attributes.duration',
                'Maximum',
            ),
        ]

        for key, cid, pattern, metric_name, metric_value, statistic in filter_specs:
            self.metric_filters[key] = self._create_metric_filter(
                cid, pattern, metric_name, metric_value, namespace
            )
            alarm_kwargs = {
                'alarm_name': f'finsight-{env_name}-{key.replace("_", "-")}',
                'metric': cloudwatch.Metric(
                    namespace=namespace,
                    metric_name=metric_name,
                    statistic=statistic,
                    period=period
                    if key != 'dashboard_latency_ms'
                    else Duration.seconds(thresholds['dashboard_latency_period_seconds']),
                ),
                'threshold': float(thresholds[key]),
                'evaluation_periods': 1,
                'treat_missing_data': cloudwatch.TreatMissingData.NOT_BREACHING,
            }
            if key == 'dashboard_latency_ms':
                alarm_kwargs['comparison_operator'] = (
                    cloudwatch.ComparisonOperator.GREATER_THAN_THRESHOLD
                )
            else:
                alarm_kwargs['comparison_operator'] = (
                    cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD
                )

            # Keep the alarm logical id stable across refactors. The deployed
            # stack owns alarms named ``finsight-{env}-<signal>`` under
            # ``<Signal>Alarm``. Deriving the id from the metric-filter id (for
            # example ``<Signal>MetricFilterAlarm``) would create *new* alarms
            # with the same AlarmName while the old ones still exist, which
            # fails CloudFormation early validation with
            # NAME_CONFLICT_VALIDATION (issue #508).
            alarm_construct_id = cid.removesuffix('MetricFilter') + 'Alarm'
            self.alarms[key] = cloudwatch.Alarm(
                self,
                alarm_construct_id,
                **alarm_kwargs,
            )

        # CloudWatch dashboard (issue #328): single pane of glass for the
        # environment — alarm states plus the structured log group the OTLP
        # spans land in. One dashboard per environment to stay inside the
        # budgeted CloudWatch cost envelope.
        self.dashboard = cloudwatch.Dashboard(
            self,
            f'AppDashboard{env_name}',
            dashboard_name=f'finsight-{env_name}',
        )
        self.dashboard.add_widgets(
            cloudwatch.TextWidget(
                markdown=f'# FinSight {env_name} — observability',
                width=24,
                height=1,
            )
        )
        self.dashboard.add_widgets(
            cloudwatch.GraphWidget(
                title='Degradation signals',
                left=[alarm.metric for alarm in self.alarms.values()],
                width=24,
                height=6,
                period=period,
            )
        )
        self.dashboard.add_widgets(
            cloudwatch.LogQueryWidget(
                title='Recent OTLP spans',
                log_group_names=[self.api_log_group.log_group_name],
                query_string=(
                    'fields @timestamp, span.name, span.attributes.fallback_3_used '
                    '| sort @timestamp desc | limit 20'
                ),
                width=24,
                height=6,
            )
        )

    def _create_metric_filter(
        self,
        construct_id: str,
        filter_pattern: str,
        metric_name: str,
        metric_value: str,
        namespace: str,
    ) -> logs.MetricFilter:
        """Create a MetricFilter targeting the API Lambda's log group.

        Centralizes the common structure so each filter only declares its
        unique pattern and metric transformation.
        """
        return logs.MetricFilter(
            self,
            construct_id,
            log_group=self.api_log_group,
            filter_pattern=logs.FilterPattern.literal(filter_pattern),
            metric_name=metric_name,
            metric_namespace=namespace,
            metric_value=metric_value,
        )

    def otlp_routing_headers(self) -> dict[str, str]:
        """OTLP routing headers targeting this stack's Observability log group.

        CloudWatch's OTLP traces endpoint requires the documented singular
        ``x-aws-log-group`` and ``x-aws-log-stream`` headers naming the
        destination. The group name is taken from the managed log group's
        ``Ref`` (not a plain string) so the cross-stack export that the Compute
        stack imports is preserved across updates; dropping it would make the
        Observability update fail with "Delete canceled. Cannot delete export
        ... as it is in use by FinSight-prod-Compute" (issue #508).
        """

        return {
            'x-aws-log-group': self.log_group.log_group_name,
            'x-aws-log-stream': self.log_stream_name,
        }

    def _grant_xray_span_indexing(self, env_name: str) -> None:
        """Allow CloudWatch Logs to index this group's spans as trace summaries.

        The log group is managed by this stack. Scope the X-Ray resource policy
        to its ARN so only spans from this group are indexed.
        """
        log_group_arn_pattern = f'{self.log_group.log_group_arn}:*'
        document = self.to_json_string(
            {
                'Version': '2012-10-17',
                'Statement': [
                    {
                        'Sid': 'IndexSpansFromAppLogGroup',
                        'Effect': 'Allow',
                        'Principal': {'Service': 'logs.amazonaws.com'},
                        'Action': 'xray:PutSpansForIndexing',
                        'Resource': '*',
                        'Condition': {
                            'StringEquals': {'aws:SourceAccount': self.account},
                            'ArnLike': {'aws:SourceArn': f'{log_group_arn_pattern}:*'},
                        },
                    },
                    {
                        'Sid': 'ReadXRayIndexingRules',
                        'Effect': 'Allow',
                        'Principal': {'Service': 'logs.amazonaws.com'},
                        'Action': 'xray:GetIndexingRules',
                        'Resource': '*',
                        'Condition': {
                            'StringEquals': {'aws:SourceAccount': self.account},
                            'ArnLike': {
                                'aws:SourceArn': (
                                    f'arn:{self.partition}:logs:{self.region}:{self.account}:*'
                                )
                            },
                        },
                    },
                ],
            }
        )
        xray.CfnResourcePolicy(
            self,
            f'SpansIndexingPolicy{env_name}',
            policy_name=f'finsight-{env_name}-spans-indexing',
            policy_document=document,
        )
