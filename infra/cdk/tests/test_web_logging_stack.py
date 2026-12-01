"""Synthesis tests for the web BFF OTLP log forwarding stack (issue #396)."""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk.assertions import Template
from stacks.web_logging import WebLoggingStack


def _template() -> Template:
    app = cdk.App()
    stack = WebLoggingStack(
        app,
        'FinSight-prod-WebLogging',
        env_name='prod',
        env_config={
            'web_logging': {
                'oidc_issuer_url': 'https://oidc.vercel.com',
                'oidc_subject': 'owner:sah-automation:project:finsight-ai:environment:production',
                'oidc_audience': 'https://oidc.vercel.com',
            }
        },
    )
    return Template.from_stack(stack)


def test_web_log_group_name_and_retention_from_config() -> None:
    template = _template()
    groups = template.find_resources('AWS::Logs::LogGroup')
    assert groups
    group = next(iter(groups.values()))
    assert group['Properties']['LogGroupName'] == '/aws/finsight/web-prod'
    assert group['Properties']['RetentionInDays'] == 30  # noqa: PLR2004


def test_iam_role_is_scoped_to_web_log_group() -> None:
    template = _template()
    policies = template.find_resources('AWS::IAM::Policy')
    assert policies
    policy = next(iter(policies.values()))
    statements = policy['Properties']['PolicyDocument']['Statement']
    assert len(statements) == 1
    stmt = statements[0]
    assert set(stmt['Action']) == {'logs:CreateLogStream', 'logs:PutLogEvents'}
    assert stmt['Effect'] == 'Allow'


def test_oidc_trust_role_exists() -> None:
    template = _template()
    roles = template.find_resources('AWS::IAM::Role')
    role_names = {r['Properties'].get('RoleName') for r in roles.values()}
    assert 'finsight-web-log-forwarder' in role_names


def test_repeated_failures_alarm_exists() -> None:
    template = _template()
    alarms = template.find_resources('AWS::CloudWatch::Alarm')
    assert alarms
    alarm_names = {a['Properties'].get('AlarmName', '') for a in alarms.values()}
    assert any('web-log-delivery-failures' in n for n in alarm_names)


def test_metric_filter_exists() -> None:
    template = _template()
    filters = template.find_resources('AWS::Logs::MetricFilter')
    assert filters
