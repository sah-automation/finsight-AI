"""Synthesis tests for the compute stack (issue #276).

The stack is deploy-neutral: these tests inspect the synthesized CloudFormation
template only. They never create AWS resources.

``AWS_REGION`` is a Lambda-reserved variable that the runtime injects
automatically, so it is deliberately absent from the declared environment.
"""

from __future__ import annotations

import json

import aws_cdk as cdk
from aws_cdk.assertions import Template
from stacks.api_gateway import ApiGatewayStack
from stacks.auth import AuthStack
from stacks.compute import ComputeStack, _app_environment
from stacks.data import DataStack
from stacks.env_config import load_envs
from stacks.messaging import MessagingStack
from stacks.network import NetworkStack
from stacks.observability import ObservabilityStack

# Pin the account/region so the region-derived OTLP endpoint is deterministic.
_ENV = cdk.Environment(account='123456789012', region='us-east-1')


def _compute_template(env_name: str = 'dev') -> Template:
    """Synthesize a compute stack wired like ``app.py`` (all sibling stacks)."""
    app = cdk.App()
    network = NetworkStack(app, f'FinSight-{env_name}-Network', env=_ENV, env_name=env_name)
    data = DataStack(
        app,
        f'FinSight-{env_name}-Data',
        env=_ENV,
        env_name=env_name,
        vpc=network.vpc,
        env_config=load_envs()[env_name],
    )
    messaging = MessagingStack(app, f'FinSight-{env_name}-Messaging', env=_ENV, env_name=env_name)
    auth = AuthStack(app, f'FinSight-{env_name}-Auth', env=_ENV, env_name=env_name)
    observability = ObservabilityStack(
        app, f'FinSight-{env_name}-Observability', env=_ENV, env_name=env_name
    )
    api_gateway = ApiGatewayStack(
        app,
        f'FinSight-{env_name}-ApiGateway',
        env=_ENV,
        env_name=env_name,
        env_config=load_envs()[env_name],
    )
    compute = ComputeStack(
        app,
        f'FinSight-{env_name}-Compute',
        env=_ENV,
        env_name=env_name,
        vpc=network.vpc,
        data=data,
        messaging=messaging,
        auth=auth,
        api_gateway=api_gateway,
        observability=observability,
    )
    return Template.from_stack(compute)


def test_observability_log_group_ref_export_is_preserved() -> None:
    """The Observability stack must keep the log-group Ref export.

    The deployed Compute stack imports ``ExportsOutputRefAppLogGroup...`` for
    OTLP routing headers. If the Observability update drops it before Compute
    is updated, CloudFormation aborts with "Delete canceled. Cannot delete
    export ... in use by FinSight-prod-Compute" (issue #508).
    """
    app = cdk.App()
    observability = ObservabilityStack(app, 'FinSight-dev-Observability', env=_ENV, env_name='dev')
    # A consumer that references the log-group name the way Compute's OTLP
    # headers do, so CDK emits the cross-stack Ref export.
    consumer = cdk.Stack(app, 'FinSight-dev-Consumer', env=_ENV)
    cdk.CfnOutput(
        consumer,
        'LogGroup',
        value=observability.otlp_routing_headers()['x-aws-log-group'],
    )
    app.synth()
    outputs = Template.from_stack(observability).to_json().get('Outputs', {})
    assert any(name.startswith('ExportsOutputRefAppLogGroup') for name in outputs), outputs


def _api_lambda(template: Template) -> dict[str, object]:
    functions = template.find_resources('AWS::Lambda::Function')
    api_functions = {key: value for key, value in functions.items() if 'ApiFunction' in key}
    assert len(api_functions) == 1, f'expected one API Lambda, found {sorted(functions)}'
    return next(iter(api_functions.values()))


def _environment_variables(template: Template) -> dict[str, object]:
    return _api_lambda(template)['Properties']['Environment']['Variables']


def test_lambda_environment_includes_otlp_endpoint_and_environment() -> None:
    variables = _environment_variables(_compute_template('dev'))

    assert 'OTLP_ENDPOINT' in variables
    assert 'ENVIRONMENT' in variables


def test_lambda_otlp_endpoint_targets_xray_traces() -> None:
    endpoint = _environment_variables(_compute_template('dev'))['OTLP_ENDPOINT']

    assert endpoint == 'https://xray.us-east-1.amazonaws.com/v1/traces'


def test_lambda_otlp_headers_are_json_routing_headers() -> None:
    """The config loader substitutes OTLP_HEADERS into a dict, so CDK must emit JSON.

    CloudWatch's OTLP traces endpoint needs the documented singular header
    names (``x-aws-log-group`` / ``x-aws-log-stream``) to store spans in the
    custom Observability log group (issue #501). The log group name is a
    cross-stack import value at synthesis time for new environments, or a
    literal string for existing environments (imported log group).
    """
    variables = _environment_variables(_compute_template('dev'))

    otlp_headers = variables['OTLP_HEADERS']
    # OTLP_HEADERS can be either a Fn::Join (token-bearing, for new envs)
    # or a literal JSON string (for existing envs with imported log group).
    # Both are valid JSON that the config loader can parse.
    otlp_headers_str = json.dumps(otlp_headers)
    assert 'x-aws-log-group' in otlp_headers_str
    assert 'x-aws-log-stream' in otlp_headers_str
    assert 'finsight-dev-api' in otlp_headers_str


def test_lambda_environment_uses_loader_environment_name() -> None:
    # The config loader only accepts development|test|staging|production, so the
    # CDK name (dev/prod) must be mapped rather than passed through verbatim.
    expected = {'dev': 'development', 'staging': 'staging', 'prod': 'production'}
    for env_name, app_environment in expected.items():
        variables = _environment_variables(_compute_template(env_name))
        assert variables['ENVIRONMENT'] == app_environment


def test_app_environment_maps_every_known_cdk_environment() -> None:
    assert _app_environment('dev') == 'development'
    assert _app_environment('staging') == 'staging'
    assert _app_environment('prod') == 'production'


def test_lambda_does_not_declare_reserved_aws_region() -> None:
    # AWS Lambda reserves AWS_REGION and injects it at runtime; CDK refuses to
    # synthesize if it is declared. This test locks in that constraint.
    variables = _environment_variables(_compute_template('dev'))
    assert 'AWS_REGION' not in variables


def test_role_is_granted_put_log_events_on_observability_log_group() -> None:
    template = _compute_template('dev')
    statements = _policy_statements(template)

    put_events = [
        statement for statement in statements if 'logs:PutLogEvents' in _actions(statement)
    ]
    assert put_events, 'expected a policy granting logs:PutLogEvents'


def test_put_log_events_is_scoped_to_the_observability_log_group() -> None:
    template = _compute_template('dev')
    statements = [
        statement
        for statement in _policy_statements(template)
        if 'logs:PutLogEvents' in _actions(statement)
    ]
    assert statements, 'expected a policy granting logs:PutLogEvents'

    for statement in statements:
        resources = statement.get('Resource')
        assert resources is not None
        # grant_write resolves to the Observability stack's log-group ARN. The
        # stacks are separate, so CDK emits a cross-stack import of the
        # AppLogGroup ARN export (the literal group name is not in the token).
        # The grant must still be scoped to that one group, never a wildcard.
        rendered = json.dumps(resources)
        assert rendered != '["*"]', 'logs grant must not be a global wildcard'
        assert 'FinSight-dev-Observability' in rendered, rendered
        assert 'AppLogGroup' in rendered, rendered


def test_role_is_granted_xray_put_trace_segments() -> None:
    """The X-Ray OTLP traces endpoint requires xray:PutTraceSegments (issue #501)."""
    template = _compute_template('dev')
    statements = _policy_statements(template)

    granted = {action for statement in statements for action in _actions(statement)}
    assert 'xray:PutTraceSegments' in granted


def _policy_statements(template: Template) -> list[dict[str, object]]:
    statements: list[dict[str, object]] = []
    for policy in template.find_resources('AWS::IAM::Policy').values():
        document = policy['Properties'].get('PolicyDocument', {})
        entries = document.get('Statement', [])
        if isinstance(entries, dict):
            entries = [entries]
        statements.extend(entries)
    return statements


def _actions(statement: dict[str, object]) -> list[str]:
    action = statement.get('Action', [])
    if isinstance(action, str):
        return [action]
    return [str(item) for item in action]


def _statement_entries(document: dict[str, object]) -> list[object]:
    """Normalize a policy document's Statement to a list of entries."""
    entries = document.get('Statement', [])
    if isinstance(entries, dict):
        return [entries]
    return list(entries)


def test_api_lambda_can_administer_the_cognito_user_pool() -> None:
    """Profile reads/writes identity attributes through the Cognito admin API.

    ``GET``/``PATCH /profile`` call ``AdminGetUser`` and
    ``AdminUpdateUserAttributes``; onboarding calls ``AdminCreateUser``,
    ``AdminConfirmSignUp`` and ``AdminAddUserToGroup``; Settings -> Users calls
    ``AdminDeleteUser``, ``AdminDisableUser``/``AdminEnableUser`` and the group
    calls that move a role. Without those grants the Lambda gets
    ``AccessDeniedException`` and the affected call returns 502.
    """
    template = _compute_template('dev')

    statements = [
        statement
        for statement in _policy_statements(template)
        if any(action.startswith('cognito-idp:') for action in _actions(statement))
    ]
    assert statements, 'expected a policy granting Cognito admin actions'

    granted = {action for statement in statements for action in _actions(statement)}
    required = {
        'cognito-idp:AdminAddUserToGroup',
        'cognito-idp:AdminConfirmSignUp',
        'cognito-idp:AdminCreateUser',
        'cognito-idp:AdminDeleteUser',
        'cognito-idp:AdminDisableUser',
        'cognito-idp:AdminEnableUser',
        'cognito-idp:AdminGetUser',
        'cognito-idp:AdminListGroupsForUser',
        'cognito-idp:AdminRemoveUserFromGroup',
        'cognito-idp:AdminUpdateUserAttributes',
        'cognito-idp:AdminUserGlobalSignOut',
    }
    assert required <= granted, required - granted

    for statement in statements:
        rendered = json.dumps(statement.get('Resource'))
        assert 'UserPool' in rendered, 'Cognito grant must target the Auth stack user pool'
        assert '*' not in rendered, 'Cognito grant must not be a wildcard'


def _compute_template_with_gateway(env_name: str = 'prod') -> Template:
    """Synthesize a compute stack including the model-gateway function (prod)."""
    app = cdk.App()
    auth = AuthStack(app, f'FinSight-{env_name}-Auth', env=_ENV, env_name=env_name)
    observability = ObservabilityStack(
        app, f'FinSight-{env_name}-Observability', env=_ENV, env_name=env_name
    )
    api_gateway = ApiGatewayStack(
        app,
        f'FinSight-{env_name}-ApiGateway',
        env=_ENV,
        env_name=env_name,
        env_config=load_envs()[env_name],
    )
    compute = ComputeStack(
        app,
        f'FinSight-{env_name}-Compute',
        env=_ENV,
        env_name=env_name,
        auth=auth,
        api_gateway=api_gateway,
        observability=observability,
    )
    return Template.from_stack(compute)


def test_api_lambda_env_wires_storage_queues_tables_and_auth() -> None:
    """The config loader substitutes ${VARS}; the stack must inject them.

    DOCUMENTS/REPORTS/BACKUPS buckets, SQS queue URLs, DynamoDB table names and
    the Cognito pool/client ids are all owned by sibling stacks, so CDK wires
    them natively (no manual console updates, no drift).
    """
    template = _compute_template('dev')
    env_vars = _environment_variables(template)

    for key in (
        'DOCUMENTS_BUCKET',
        'REPORTS_BUCKET',
        'BACKUPS_BUCKET',
        'BILLING_EXPORT_BUCKET',
        'COGNITO_USER_POOL_ID',
        'COGNITO_CLIENT_ID',
        'METERING_TABLE',
        'ANSWER_CACHE_TABLE',
        'ROLE_CACHE_TABLE',
        'INGESTION_QUEUE_URL',
        'REPROCESSING_QUEUE_URL',
        'REPORTS_QUEUE_URL',
        'DLQ_URL',
    ):
        assert env_vars.get(key), f'API Lambda env missing {key}'

    # Bucket names follow the finsight-<env>-<purpose> convention and must
    # reference the data stack's buckets (cross-stack Ref), not literals.
    assert 'FinSight-dev-Data' in str(env_vars['DOCUMENTS_BUCKET'])


def test_api_fn_can_invoke_gateway_function_url() -> None:
    """The API Lambda may call the gateway function URL over SigV4 (IAM auth).

    Function URLs with AWS_IAM auth require ``lambda:InvokeFunctionUrl`` *and*
    ``lambda:InvokeFunction``; ``grant_invoke`` only grants the latter
    (regression: SigV4 calls to the gateway URL failed with HTTP 403).
    """
    template = _compute_template_with_gateway('prod')

    url_statements = [
        s
        for policy in template.find_resources('AWS::IAM::Policy').values()
        for s in _statement_entries(policy['Properties'].get('PolicyDocument', {}))
        if isinstance(s, dict) and 'lambda:InvokeFunctionUrl' in s.get('Action', [])
    ]
    assert url_statements, 'expected a policy granting lambda:InvokeFunctionUrl'
    statement = url_statements[0]
    assert 'lambda:InvokeFunction' in statement['Action']
    condition = statement.get('Condition') or {}
    assert condition.get('StringEquals', {}).get('lambda:FunctionUrlAuthType') == 'AWS_IAM', (
        statement
    )


def _role_permissions_for_function(
    template: Template, function_fragment: str
) -> tuple[set[str], list[object]]:
    """Return the IAM actions and resources granted to a Lambda function's role."""
    functions = template.find_resources('AWS::Lambda::Function')
    function = next(value for key, value in functions.items() if function_fragment in key)
    role_ref = function['Properties'].get('Role', {})
    role_id = role_ref.get('Fn::GetAtt', [None])[0] if isinstance(role_ref, dict) else None
    assert role_id, f'{function_fragment} has no role reference'

    actions: set[str] = set()
    resources: list[object] = []
    for policy in template.find_resources('AWS::IAM::Policy').values():
        roles = policy['Properties'].get('Roles', [])
        if role_id not in json.dumps(roles):
            continue
        for statement in _statement_entries(policy['Properties'].get('PolicyDocument', {})):
            actions.update(_actions(statement))
            resources.append(statement.get('Resource'))
    return actions, resources


def test_gateway_role_can_invoke_bedrock_models() -> None:
    """The gateway calls Bedrock from the process environment (no API key).

    Chat uses ``InvokeModelWithResponseStream`` and embeddings use
    ``InvokeModel``. Cross-region inference profiles (the prod answer chain)
    route to the optimal region's foundation-model ARN — litellm resolves the
    profile client-side since 1.113 and the data-plane call carries that
    resolved ARN (prod denial on ``us-east-2::foundation-model/...``, Dec
    2026) — so foundation-model grants must span every region. Inference
    profiles stay in-region. Never a global wildcard.
    """
    actions, resources = _role_permissions_for_function(
        _compute_template_with_gateway('prod'), 'GatewayFunction'
    )

    assert {'bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'} <= actions
    rendered = json.dumps(resources)
    assert 'bedrock:*::foundation-model/*' in rendered
    assert 'inference-profile/*' in rendered
    assert rendered != '["*"]'


def _statements_for_function(template: Template, function_fragment: str) -> list[dict]:
    """Return every IAM policy statement attached to a Lambda function's role."""
    functions = template.find_resources('AWS::Lambda::Function')
    function = next(value for key, value in functions.items() if function_fragment in key)
    role_ref = function['Properties'].get('Role', {})
    role_id = role_ref.get('Fn::GetAtt', [None])[0] if isinstance(role_ref, dict) else None
    assert role_id, f'{function_fragment} has no role reference'

    statements: list[dict] = []
    for policy in template.find_resources('AWS::IAM::Policy').values():
        roles = policy['Properties'].get('Roles', [])
        if role_id not in json.dumps(roles):
            continue
        statements.extend(
            entry
            for entry in _statement_entries(policy['Properties'].get('PolicyDocument', {}))
            if isinstance(entry, dict)
        )
    return statements


def test_api_role_can_rerank_with_bedrock() -> None:
    """Prod reranking runs in the API Lambda via bedrock-agent-runtime.

    The Rerank API authorizes ``bedrock:Rerank`` against ``*`` — the action
    does not accept foundation-model ARN scoping (prod AccessDenied on
    ``bedrock:Rerank`` despite an ARN-scoped allow, Dec 2026; AWS "Permissions
    for reranking in Amazon Bedrock" requires ``bedrock:Rerank`` on ``*``).
    The service also invokes the reranker model on the caller's behalf, so the
    role needs ``bedrock:InvokeModel`` on the model resources.
    """
    template = _compute_template_with_gateway('prod')
    statements = _statements_for_function(template, 'ApiFunction')

    rerank_statements = [s for s in statements if 'bedrock:Rerank' in _actions(s)]
    assert rerank_statements, 'API role is missing bedrock:Rerank'
    for statement in rerank_statements:
        resource = statement.get('Resource')
        allowed = resource == '*' or (isinstance(resource, list) and '*' in resource)
        assert allowed, f'bedrock:Rerank must be granted on "*" (no ARN scoping): {statement}'

    actions: set[str] = set()
    resources: list[object] = []
    for statement in statements:
        actions.update(_actions(statement))
        resources.append(statement.get('Resource'))
    assert 'bedrock:InvokeModel' in actions, (
        'the Rerank API invokes the reranker model for the caller; '
        'the role needs bedrock:InvokeModel on the model resources'
    )
    assert 'foundation-model' in json.dumps(resources)


def test_api_role_can_subscribe_marketplace_models() -> None:
    """Cohere Rerank is an AWS Marketplace model.

    Bedrock creates the Marketplace subscription automatically on first invoke,
    but only when the calling role can perform ``aws-marketplace:Subscribe`` /
    ``ViewSubscriptions`` (prod ValidationException "Model access is denied due
    to ... aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe", Dec
    2026; AWS re:Post "Resolve AWS Marketplace permission errors in Bedrock",
    updated 2026-11-17). Marketplace actions do not accept resource-level
    scoping, so the grant is on ``*``.
    """
    template = _compute_template_with_gateway('prod')
    statements = _statements_for_function(template, 'ApiFunction')

    required = {'aws-marketplace:Subscribe', 'aws-marketplace:ViewSubscriptions'}
    marketplace_statements = [s for s in statements if required & set(_actions(s))]
    assert marketplace_statements, (
        'the Cohere reranker is a Marketplace model; the API role needs '
        'aws-marketplace:Subscribe + ViewSubscriptions to complete the '
        'automatic subscription on first invoke'
    )
    for statement in marketplace_statements:
        resource = statement.get('Resource')
        allowed = resource == '*' or (isinstance(resource, list) and '*' in resource)
        assert allowed, f'marketplace grants must be on "*" (no scoping): {statement}'


def test_non_bedrock_environment_has_no_marketplace_grants() -> None:
    """Marketplace grants are rerank-specific and Bedrock-only; dev/staging use
    another reranker provider, so their roles must stay free of them."""
    actions, _ = _role_permissions_for_function(_compute_template('dev'), 'ApiFunction')

    assert not {action for action in actions if action.startswith('aws-marketplace:')}


def test_non_bedrock_environment_has_no_bedrock_grants() -> None:
    """Dev/staging use another provider; their roles stay free of Bedrock actions."""
    actions, _ = _role_permissions_for_function(_compute_template('dev'), 'ApiFunction')

    assert not {action for action in actions if action.startswith('bedrock:')}
