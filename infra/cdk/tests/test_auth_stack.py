"""Synthesis tests for the auth stack (Cognito user pool and app client)."""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk.assertions import Template
from stacks.auth import AuthStack


def _template(env_name: str = 'prod') -> Template:
    app = cdk.App()
    stack = AuthStack(
        app,
        f'FinSight-{env_name}-Auth',
        env=cdk.Environment(account='123456789012', region='us-east-1'),
        env_name=env_name,
    )
    return Template.from_stack(stack)


def test_app_client_allows_admin_user_password_auth() -> None:
    """The deploy pipeline obtains a smoke-test JWT via admin-initiate-auth.

    There is no hosted UI or OAuth flow in the pipeline, so the app client
    must explicitly allow the ADMIN_USER_PASSWORD auth flow (with SRP as the
    interactive default). Without it the smoke gate cannot authenticate.
    """
    template = _template('prod')
    clients = template.find_resources('AWS::Cognito::UserPoolClient')
    assert len(clients) == 1
    explicit = next(iter(clients.values()))['Properties'].get('ExplicitAuthFlows', [])
    assert 'ALLOW_ADMIN_USER_PASSWORD_AUTH' in explicit, explicit
    assert 'ALLOW_USER_SRP_AUTH' in explicit, explicit


def test_pre_token_generation_trigger_attached() -> None:
    """The user pool has the PreTokenGeneration Lambda trigger configured.

    This trigger injects Company and Role custom attributes into access token
    and ID token claims so that verified claims carry the Company on every request.
    """
    template = _template('prod')

    # Find the user pool
    user_pools = template.find_resources('AWS::Cognito::UserPool')
    assert len(user_pools) == 1
    user_pool = next(iter(user_pools.values()))

    # Check LambdaConfig has PreTokenGeneration
    lambda_config = user_pool['Properties'].get('LambdaConfig', {})
    assert 'PreTokenGeneration' in lambda_config, (
        f'LambdaConfig missing PreTokenGeneration: {lambda_config}'
    )
    pre_token_gen_arn = lambda_config['PreTokenGeneration']
    assert pre_token_gen_arn is not None, 'PreTokenGeneration ARN is None'


def test_pre_token_generation_lambda_has_logging_permissions() -> None:
    """The PreTokenGeneration Lambda function has CloudWatch Logs permissions.

    Least privilege: it only needs logging permission, no Cognito or DB access.
    """
    template = _template('prod')

    # Find the PreTokenGeneration Lambda function
    functions = template.find_resources('AWS::Lambda::Function')
    pre_token_gen_functions = [
        (logical_id, fn)
        for logical_id, fn in functions.items()
        if 'PreTokenGenerationLambda' in logical_id
    ]
    assert len(pre_token_gen_functions) == 1, (
        f'Expected exactly one PreTokenGenerationLambda, found {len(pre_token_gen_functions)}'
    )
    _, function = pre_token_gen_functions[0]

    # Check the function's role has logging permissions
    role_arn = function['Properties'].get('Role')
    assert role_arn is not None, 'Lambda function missing Role'

    # The role should be referenced; check it has the logging policy
    # (CDK creates the role inline, so we check the template for the policy)
    roles = template.find_resources('AWS::IAM::Role')
    pre_token_gen_roles = [
        (logical_id, role)
        for logical_id, role in roles.items()
        if 'PreTokenGenerationLambdaRole' in logical_id
    ]
    assert len(pre_token_gen_roles) == 1, (
        f'Expected exactly one PreTokenGenerationLambdaRole, found {len(pre_token_gen_roles)}'
    )
    _, role = pre_token_gen_roles[0]

    # Check the role has a policy with logs permissions
    policies = role['Properties'].get('Policies', [])
    assert len(policies) >= 1, 'PreTokenGenerationLambdaRole missing policies'
    logging_policy_found = False
    for policy in policies:
        statements = policy['PolicyDocument'].get('Statement', [])
        for stmt in statements:
            actions = stmt.get('Action', [])
            if isinstance(actions, str):
                actions = [actions]
            if any('logs:' in action for action in actions):
                logging_policy_found = True
                break
    assert logging_policy_found, 'PreTokenGenerationLambdaRole missing logs permissions'


def test_existing_triggers_still_attached() -> None:
    """PreSignUp and PostConfirmation triggers remain attached after adding PreTokenGeneration."""
    template = _template('prod')

    user_pools = template.find_resources('AWS::Cognito::UserPool')
    assert len(user_pools) == 1
    user_pool = next(iter(user_pools.values()))

    lambda_config = user_pool['Properties'].get('LambdaConfig', {})
    assert 'PreSignUp' in lambda_config, 'PreSignUp trigger missing'
    assert 'PostConfirmation' in lambda_config, 'PostConfirmation trigger missing'
    assert 'PreTokenGeneration' in lambda_config, 'PreTokenGeneration trigger missing'
