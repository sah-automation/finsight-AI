"""CDK stack: web BFF OTLP log forwarding target (issue #396).

Creates the CloudWatch Logs group the web BFF forwards allow-listed fields
into (``/aws/finsight/web-prod`` by default, name and retention sourced from
``config/{env}.yaml`` ``web.vercel.*``), the Vercel-OIDC-trusted IAM role the
BFF assumes inside the request handler, scoped to ``logs:PutLogEvents`` and
``logs:CreateLogStream`` on that group only, and a metric filter + alarm that
fires on repeated forwarding failures (records carrying the ``log-delivery``
endpoint marker).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from aws_cdk import (
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import (
    aws_cloudwatch as cloudwatch,
)
from aws_cdk import (
    aws_iam as iam,
)
from aws_cdk import (
    aws_logs as logs,
)
from constructs import Construct

__all__ = ['WebLoggingStack']

# Build a retention-days -> RetentionDays enum map from the CDK enum so the
# value is config-driven while only CloudWatch-supported periods are accepted.
_RETENTION_BY_DAYS: dict[int, logs.RetentionDays] = {
    1: logs.RetentionDays.ONE_DAY,
    3: logs.RetentionDays.THREE_DAYS,
    5: logs.RetentionDays.FIVE_DAYS,
    7: logs.RetentionDays.ONE_WEEK,
    14: logs.RetentionDays.TWO_WEEKS,
    30: logs.RetentionDays.ONE_MONTH,
    60: logs.RetentionDays.TWO_MONTHS,
    90: logs.RetentionDays.THREE_MONTHS,
    120: logs.RetentionDays.FOUR_MONTHS,
    150: logs.RetentionDays.FIVE_MONTHS,
    180: logs.RetentionDays.SIX_MONTHS,
    365: logs.RetentionDays.ONE_YEAR,
    400: logs.RetentionDays.THIRTEEN_MONTHS,
    545: logs.RetentionDays.EIGHTEEN_MONTHS,
    731: logs.RetentionDays.TWO_YEARS,
    1096: logs.RetentionDays.THREE_YEARS,
    1827: logs.RetentionDays.FIVE_YEARS,
    2192: logs.RetentionDays.SIX_YEARS,
    2557: logs.RetentionDays.SEVEN_YEARS,
    2922: logs.RetentionDays.EIGHT_YEARS,
    3288: logs.RetentionDays.NINE_YEARS,
    3653: logs.RetentionDays.TEN_YEARS,
}


def _load_web_logging_config(env_name: str) -> dict[str, Any]:
    """Read ``web.vercel.*`` from the application config, failing loudly."""

    candidates = [
        Path(__file__).resolve().parents[3] / 'config' / f'{env_name}.yaml',
        Path.cwd().parents[1] / 'config' / f'{env_name}.yaml',
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        data = yaml.safe_load(candidate.read_text(encoding='utf-8')) or {}
        if not isinstance(data, dict):
            continue
        web = data.get('web')
        if not isinstance(web, dict):
            continue
        vercel = web.get('vercel')
        if not isinstance(vercel, dict):
            continue
        log_group = vercel.get('otlp_log_group')
        retention = vercel.get('log_retention_days')
        if not isinstance(log_group, str) or not log_group.strip():
            raise ValueError(f'web.vercel.otlp_log_group missing/invalid in {candidate}')
        if not isinstance(retention, int) or retention <= 0:
            raise ValueError(f'web.vercel.log_retention_days missing/invalid in {candidate}')
        if retention not in _RETENTION_BY_DAYS:
            raise ValueError(
                f'web.vercel.log_retention_days={retention} is not a supported '
                f'CloudWatch retention period'
            )
        return {'log_group': log_group.strip(), 'retention_days': retention}
    raise ValueError(f'web.vercel config not found for environment {env_name!r}')


class WebLoggingStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        env_name: str,
        env_config: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.env_name = env_name
        cfg = _load_web_logging_config(env_name)
        log_group_name = cfg['log_group']
        retention_days = cfg['retention_days']

        web_logging_cfg = (
            (env_config or {}).get('web_logging') if isinstance(env_config, dict) else None
        )
        if not isinstance(web_logging_cfg, dict):
            web_logging_cfg = {}

        removal_policy = RemovalPolicy.RETAIN if env_name == 'prod' else RemovalPolicy.DESTROY

        self.log_group = logs.LogGroup(
            self,
            f'WebLogGroup{env_name}',
            log_group_name=log_group_name,
            retention=_RETENTION_BY_DAYS[retention_days],
            removal_policy=removal_policy,
        )

        # Vercel OIDC provider (issuer https://oidc.vercel.com). The issuer URL
        # is configurable per environment to support team-scoped issuers.
        issuer_url = web_logging_cfg.get('oidc_issuer_url') or 'https://oidc.vercel.com'
        if not isinstance(issuer_url, str) or not issuer_url.strip():
            raise ValueError('web_logging.oidc_issuer_url must be a non-empty string')
        issuer_url = issuer_url.strip().rstrip('/')
        self.oidc_provider = iam.OpenIdConnectProvider(
            self,
            'VercelOidcProvider',
            url=issuer_url,
            client_ids=[issuer_url],
        )

        # Subject claim identifying the production deployment. Configurable so
        # the owner can scope the trust to their team/project/environment.
        subject = web_logging_cfg.get('oidc_subject')
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError(
                'web_logging.oidc_subject is required for the Vercel OIDC trust '
                '(e.g. "owner:<team>:project:<project>:environment:production")'
            )
        subject = subject.strip()

        audience = web_logging_cfg.get('oidc_audience') or issuer_url
        if not isinstance(audience, str) or not audience.strip():
            raise ValueError('web_logging.oidc_audience must be a non-empty string')
        audience = audience.strip()

        self.role = iam.Role(
            self,
            'WebLogForwarderRole',
            role_name='finsight-web-log-forwarder',
            assumed_by=iam.FederatedPrincipal(
                self.oidc_provider.open_id_connect_provider_arn,
                conditions={
                    'StringEquals': {
                        f'{issuer_url.replace("https://", "")}:aud': audience,
                        f'{issuer_url.replace("https://", "")}:sub': subject,
                    }
                },
                assume_role_action='sts:AssumeRoleWithWebIdentity',
            ),
        )
        self.role.add_to_policy(
            iam.PolicyStatement(
                actions=['logs:CreateLogStream', 'logs:PutLogEvents'],
                resources=[f'{self.log_group.log_group_arn}:*'],
            )
        )

        # Metric filter + alarm for repeated forwarding failures. The web BFF
        # writes a failure marker record (endpoint="log-delivery") to this group
        # via the CloudWatch Logs API when an OTLP delivery fails; repeated
        # markers fire the alarm.
        self.metric_filter = logs.MetricFilter(
            self,
            'WebLogDeliveryFailuresMetricFilter',
            log_group=self.log_group,
            filter_pattern=logs.FilterPattern.literal('{ $.endpoint = "log-delivery" }'),
            metric_name='web_log_delivery_failures',
            metric_namespace=f'FinSight/{env_name}',
            metric_value='1',
        )
        self.alarm = cloudwatch.Alarm(
            self,
            'WebLogDeliveryFailuresAlarm',
            alarm_name=f'finsight-{env_name}-web-log-delivery-failures',
            metric=cloudwatch.Metric(
                namespace=f'FinSight/{env_name}',
                metric_name='web_log_delivery_failures',
                statistic='Sum',
                period=Duration.minutes(5),
            ),
            threshold=3.0,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
