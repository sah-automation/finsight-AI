"""Synthesis tests for the web BFF AWS runtime stack (issues #396, #475).

The stack owns the Vercel-OIDC-trusted role the BFF assumes inside a request:
it forwards allow-listed logs and reads/writes the session table. It must not
grant anything wider than those two jobs.
"""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk.assertions import Template
from stacks.web_logging import WebLoggingStack


def _template(with_sessions: bool = True) -> Template:
    app = cdk.App()
    sessions = None
    if with_sessions:
        # An imported table with a literal ARN keeps the stack self-contained.
        helper = cdk.Stack(app, 'ImportedData')
        sessions = dynamodb.Table.from_table_arn(
            helper,
            'Sessions',
            'arn:aws:dynamodb:us-east-1:069632763967:table/finsight-prod-sessions',
        )
    stack = WebLoggingStack(
        app,
        'FinSight-prod-WebLogging',
        env_name='prod',
        env_config={
            'web_logging': {
                'oidc_issuer_url': 'https://oidc.vercel.com/sah-automation',
                'oidc_subject': 'owner:sah-automation:project:finsight-ai:environment:production',
                'oidc_audience': 'https://vercel.com/sah-automation',
            }
        },
        sessions_table=sessions,
    )
    return Template.from_stack(stack)


def _statements(template: Template) -> list[dict[str, object]]:
    statements: list[dict[str, object]] = []
    for policy in template.find_resources('AWS::IAM::Policy').values():
        statements.extend(policy['Properties']['PolicyDocument']['Statement'])
    return statements


def test_web_log_group_name_and_retention_from_config() -> None:
    groups = _template().find_resources('AWS::Logs::LogGroup')
    assert groups
    group = next(iter(groups.values()))
    assert group['Properties']['LogGroupName'] == '/aws/finsight/web-prod'
    assert group['Properties']['RetentionInDays'] == 30  # noqa: PLR2004


def test_role_is_scoped_to_the_web_log_group() -> None:
    statements = _statements(_template())
    log_statements = [s for s in statements if 'logs:PutLogEvents' in s.get('Action', [])]
    assert len(log_statements) == 1
    stmt = log_statements[0]
    assert set(stmt['Action']) == {'logs:CreateLogStream', 'logs:PutLogEvents'}
    assert stmt['Effect'] == 'Allow'
    assert stmt['Resource']['Fn::Join'][1][-1] == ':*'


def test_role_reads_and_writes_only_the_sessions_table() -> None:
    statements = _statements(_template())
    session_statements = [s for s in statements if 'dynamodb:GetItem' in s.get('Action', [])]
    assert len(session_statements) == 1
    stmt = session_statements[0]
    assert set(stmt['Action']) == {
        'dynamodb:GetItem',
        'dynamodb:PutItem',
        'dynamodb:DeleteItem',
    }
    assert stmt['Effect'] == 'Allow'
    assert 'finsight-prod-sessions' in str(stmt['Resource'])


def test_no_session_access_without_a_table() -> None:
    statements = _statements(_template(with_sessions=False))
    assert not [s for s in statements if 'dynamodb:GetItem' in s.get('Action', [])]


def test_oidc_provider_registers_the_team_issuer_and_audience() -> None:
    providers = _template().find_resources('AWS::IAM::OIDCProvider')
    provider = next(iter(providers.values()))

    assert provider['Properties']['Url'] == 'https://oidc.vercel.com/sah-automation'
    assert provider['Properties']['ClientIdList'] == ['https://vercel.com/sah-automation']
    # A custom-resource provider would need a Node runtime Lambda; none is used.
    assert not _template().find_resources('Custom::AWSCDKOpenIdConnectProvider')


def _runtime_role(template: Template) -> dict[str, object]:
    """The role whose trust policy federates the Vercel OIDC provider."""
    for role in template.find_resources('AWS::IAM::Role').values():
        statements = role['Properties']['AssumeRolePolicyDocument']['Statement']
        if any(s.get('Action') == 'sts:AssumeRoleWithWebIdentity' for s in statements):
            return role
    raise AssertionError('no Vercel-OIDC-trusted role found')


def test_runtime_role_name_stays_inside_the_deploy_policy_scope() -> None:
    # The deploy role may only create role/FinSight-*, so the name must be
    # CDK-generated (or FinSight-prefixed) rather than finsight-prod-*.
    assert _runtime_role(_template())['Properties'].get('RoleName') is None


def test_role_assume_policy_is_federated_on_the_vercel_subject() -> None:
    role = _runtime_role(_template())
    statement = role['Properties']['AssumeRolePolicyDocument']['Statement'][0]

    assert statement['Action'] == 'sts:AssumeRoleWithWebIdentity'
    conditions = statement['Condition']['StringEquals']
    assert conditions['oidc.vercel.com/sah-automation:aud'] == 'https://vercel.com/sah-automation'
    assert conditions['oidc.vercel.com/sah-automation:sub'] == (
        'owner:sah-automation:project:finsight-ai:environment:production'
    )


def test_session_role_arn_is_exported_to_ssm_for_the_web_env_sync() -> None:
    template = _template()
    parameters = template.find_resources('AWS::SSM::Parameter')
    by_name = {p['Properties']['Name']: p for p in parameters.values()}

    parameter = by_name['/finsight/prod/web/WEB_SESSION_ROLE_ARN']
    assert parameter['Properties']['Type'] == 'String'
    value = parameter['Properties']['Value']
    assert value['Fn::GetAtt'][1] == 'Arn'
    assert value['Fn::GetAtt'][0] in template.find_resources('AWS::IAM::Role')


def test_repeated_failures_alarm_exists() -> None:
    alarms = _template().find_resources('AWS::CloudWatch::Alarm')
    assert alarms
    alarm_names = {a['Properties'].get('AlarmName', '') for a in alarms.values()}
    assert any('web-log-delivery-failures' in n for n in alarm_names)


def test_metric_filter_exists() -> None:
    filters = _template().find_resources('AWS::Logs::MetricFilter')
    assert filters
