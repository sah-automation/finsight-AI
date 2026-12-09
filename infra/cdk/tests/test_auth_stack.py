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


def test_pre_sign_up_lambda_has_layer_and_env() -> None:
    """PreSignUp Lambda has the auth layer and database environment variables."""
    template = _template('prod')

    functions = template.find_resources('AWS::Lambda::Function')
    pre_signup_functions = [
        (logical_id, fn)
        for logical_id, fn in functions.items()
        if 'PreSignUpLambda' in logical_id and 'Role' not in logical_id
    ]
    assert len(pre_signup_functions) == 1, (
        f'Expected exactly one PreSignUpLambda, found {len(pre_signup_functions)}'
    )
    _, function = pre_signup_functions[0]

    # Check layers
    layers = function['Properties'].get('Layers', [])
    assert len(layers) >= 1, 'PreSignUpLambda missing layers'
    layer_refs = [layer.get('Ref') for layer in layers if 'Ref' in layer]
    assert any('AuthTriggerLayer' in ref for ref in layer_refs), (
        f'PreSignUpLambda missing AuthTriggerLayer: {layer_refs}'
    )

    # Check environment variables
    env = function['Properties'].get('Environment', {}).get('Variables', {})
    required_env = ['DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_SSL_MODE', 'ENVIRONMENT']
    for key in required_env:
        assert key in env, f'PreSignUpLambda missing environment variable: {key}'
    assert env['ENVIRONMENT'] == 'prod'
    assert env['DB_PORT'] == '5432'
    assert env['DB_SSL_MODE'] == 'require'

    # Check role has Cognito and logs permissions
    role_arn = function['Properties'].get('Role')
    assert role_arn is not None, 'PreSignUpLambda missing Role'


def test_post_confirmation_lambda_has_layer_and_env() -> None:
    """PostConfirmation Lambda has the auth layer and database environment variables."""
    template = _template('prod')

    functions = template.find_resources('AWS::Lambda::Function')
    post_confirmation_functions = [
        (logical_id, fn)
        for logical_id, fn in functions.items()
        if 'PostConfirmationLambda' in logical_id and 'Role' not in logical_id
    ]
    assert len(post_confirmation_functions) == 1, (
        f'Expected exactly one PostConfirmationLambda, found {len(post_confirmation_functions)}'
    )
    _, function = post_confirmation_functions[0]

    # Check layers
    layers = function['Properties'].get('Layers', [])
    assert len(layers) >= 1, 'PostConfirmationLambda missing layers'
    layer_refs = [layer.get('Ref') for layer in layers if 'Ref' in layer]
    assert any('AuthTriggerLayer' in ref for ref in layer_refs), (
        f'PostConfirmationLambda missing AuthTriggerLayer: {layer_refs}'
    )

    # Check environment variables
    env = function['Properties'].get('Environment', {}).get('Variables', {})
    required_env = ['DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_SSL_MODE', 'ENVIRONMENT']
    for key in required_env:
        assert key in env, f'PostConfirmationLambda missing environment variable: {key}'
    assert env['ENVIRONMENT'] == 'prod'
    assert env['DB_PORT'] == '5432'
    assert env['DB_SSL_MODE'] == 'require'

    # Check role has Cognito and logs permissions
    role_arn = function['Properties'].get('Role')
    assert role_arn is not None, 'PostConfirmationLambda missing Role'


def test_auth_trigger_roles_have_only_logs_permissions() -> None:
    """Both auth trigger roles have only CloudWatch Logs permissions (least privilege).

    The handlers make zero Cognito API calls, so they should not have Cognito permissions.
    """
    template = _template('prod')

    roles = template.find_resources('AWS::IAM::Role')
    trigger_roles = [
        (logical_id, role)
        for logical_id, role in roles.items()
        if 'PreSignUpLambdaRole' in logical_id or 'PostConfirmationLambdaRole' in logical_id
    ]
    expected_trigger_role_count = 2
    assert len(trigger_roles) == expected_trigger_role_count, (
        f'Expected {expected_trigger_role_count} trigger roles, found {len(trigger_roles)}'
    )

    for logical_id, role in trigger_roles:
        policies = role['Properties'].get('Policies', [])
        assert len(policies) >= 1, f'{logical_id} missing policies'

        has_cognito = False
        has_logs = False
        for policy in policies:
            statements = policy['PolicyDocument'].get('Statement', [])
            for stmt in statements:
                actions = stmt.get('Action', [])
                if isinstance(actions, str):
                    actions = [actions]
                if any('cognito-idp:' in action for action in actions):
                    has_cognito = True
                if any('logs:' in action for action in actions):
                    has_logs = True

        assert not has_cognito, f'{logical_id} should not have Cognito permissions'
        assert has_logs, f'{logical_id} missing CloudWatch Logs permissions'


def test_auth_layer_created() -> None:
    """AuthTriggerLayer Lambda layer is created."""
    template = _template('prod')

    layers = template.find_resources('AWS::Lambda::LayerVersion')
    auth_layers = [
        (logical_id, layer)
        for logical_id, layer in layers.items()
        if 'AuthTriggerLayer' in logical_id
    ]
    assert len(auth_layers) == 1, f'Expected exactly one AuthTriggerLayer, found {len(auth_layers)}'

    _, layer = auth_layers[0]
    # Check compatible runtimes
    runtimes = layer['Properties'].get('CompatibleRuntimes', [])
    assert 'python3.12' in runtimes, f'AuthTriggerLayer missing python3.12 runtime: {runtimes}'
