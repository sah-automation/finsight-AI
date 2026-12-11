"""CDK stack: web BFF AWS runtime identity (issues #396, #475).

Creates the CloudWatch Logs group the web BFF forwards allow-listed fields
into (``/aws/finsight/web-prod`` by default, name and retention sourced from
``config/{env}.yaml`` ``web.vercel.*``), the Vercel-OIDC-trusted IAM role the
BFF assumes inside a request, and a metric filter + alarm that fires on
repeated forwarding failures (records carrying the ``log-delivery`` endpoint
marker).

The same role is the BFF's only AWS identity: it may append to the web log
group and read/write the session table. Vercel stores no long-lived AWS keys;
``x-vercel-oidc-token`` is exchanged for short-lived credentials per request.
The role ARN is exported to SSM so ``scripts/sync_vercel_env.py`` can publish
it as ``WEB_SESSION_ROLE_ARN``.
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
    aws_dynamodb as dynamodb,
)
from aws_cdk import (
    aws_iam as iam,
)
from aws_cdk import (
    aws_logs as logs,
)
from aws_cdk import (
    aws_ssm as ssm,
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
        sessions_table: dynamodb.ITable | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.env_name = env_name
        self.sessions_table = sessions_table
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

        # Vercel OIDC provider (team issuer mode:
        # https://oidc.vercel.com/<team>). The token's aud claim is the team
        # URL, so it must be the provider's registered client id.
        issuer_url = web_logging_cfg.get('oidc_issuer_url')
        if not isinstance(issuer_url, str) or not issuer_url.strip():
            raise ValueError('web_logging.oidc_issuer_url is required')
        issuer_url = issuer_url.strip().rstrip('/')

        # Audience claim pinned in the trust policy (the team URL unless the
        # token is minted with a custom audience).
        audience = web_logging_cfg.get('oidc_audience')
        if not isinstance(audience, str) or not audience.strip():
            raise ValueError('web_logging.oidc_audience is required')
        audience = audience.strip()

        # Native CloudFormation resource, not iam.OpenIdConnectProvider: the L2
        # computes thumbprints with a Node 20 custom-resource Lambda, and
        # Lambda no longer accepts nodejs20.x. IAM now validates the issuer's
        # TLS chain against well-known CAs, so no thumbprint list is needed.
        self.oidc_provider = iam.CfnOIDCProvider(
            self,
            'VercelOidcProvider',
            url=issuer_url,
            client_id_list=[audience],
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

        self.role = iam.Role(
            self,
            'WebRuntimeRole',
            # The name is CDK-generated on purpose: the deploy role's
            # iam:CreateRole/PutRolePolicy grants are scoped to role/FinSight-*.
            assumed_by=iam.FederatedPrincipal(
                self.oidc_provider.attr_arn,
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

        # Sessions live in DynamoDB and the BFF is the only writer. Grant the
        # three operations the opaque-session-id access pattern needs, on the
        # table ARN only.
        if sessions_table is not None:
            sessions_table.grant(
                self.role,
                'dynamodb:GetItem',
                'dynamodb:PutItem',
                'dynamodb:DeleteItem',
            )

        # Publish the role ARN for the closed web env sync. The value is an
        # identifier, not a credential, so a plain String parameter is right.
        self.session_role_arn_parameter = ssm.StringParameter(
            self,
            'WebSessionRoleArnParameter',
            parameter_name=f'/finsight/{env_name}/web/WEB_SESSION_ROLE_ARN',
            string_value=self.role.role_arn,
            description='Vercel-OIDC role the web BFF assumes for sessions and log forwarding',
        )

        # Log group name for the BFF to forward logs to
        self.log_group_name_parameter = ssm.StringParameter(
            self,
            'WebLogGroupNameParameter',
            parameter_name=f'/finsight/{env_name}/web/WEB_LOG_GROUP',
            string_value=self.log_group.log_group_name,
            description='CloudWatch Logs group for web BFF log forwarding',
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
