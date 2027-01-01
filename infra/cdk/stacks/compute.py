"""Compute stack: Lambda functions, API Gateway, and scoped permissions."""

from __future__ import annotations

import json
from typing import Any

from aws_cdk import CfnResource, Duration, Stack
from aws_cdk import aws_apigatewayv2 as apigatewayv2
from aws_cdk import aws_apigatewayv2_authorizers as apigatewayv2_auth
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from constructs import Construct

from stacks.env_config import load_env_config, uses_bedrock
from stacks.lambda_stack_base import LambdaStackBase, _app_environment, _execution_policies

PLACEHOLDER_CODE = """\
def handler(event, context):
    raise RuntimeError('build dist/lambda/api.zip before deploying')
"""


class ComputeStack(LambdaStackBase):
    """Lambda functions for the API entrypoints."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        env_name: str,
        vpc: object = None,
        data: object = None,
        messaging: object = None,
        auth: object = None,
        api_gateway: object = None,
        lambda_zip: str | None = None,
        gateway_zip: str | None = None,
        step_functions: object = None,
        ingestion_functions: dict[str, lambda_.Function] | None = None,
        workflow: object = None,
        workflows: object = None,
        state_machine: object = None,
        observability: object = None,
        **kwargs: object,
    ) -> None:
        super().__init__(
            scope,
            construct_id,
            env_name,
            vpc=vpc,
            data=data,
            messaging=messaging,
            auth=auth,
            observability=observability,
            **kwargs,
        )

        self.auth = auth
        self.api_gateway = api_gateway

        zip_path = lambda_zip
        code = (
            lambda_.Code.from_asset(zip_path)
            if zip_path
            else lambda_.Code.from_inline(PLACEHOLDER_CODE)
        )

        self.api_fn = self._create_lambda_function(
            construct_id=f'ApiFunction{env_name}',
            function_name=f'finsight-{env_name}-api',
            handler='finsight.entrypoints.api.main.handler',
            code=code,
            config_key='api',
        )

        # Model-gateway function: only for environments where llm_transport=remote_gateway
        self.gateway_fn = None
        env_config = self._load_env_config(env_name)
        bedrock_enabled = uses_bedrock(env_name, env_config)
        if bedrock_enabled:
            # Rerank runs in the API Lambda (the gateway only proxies chat and
            # embeddings), so the API role needs the rerank action.
            self.grant_bedrock_rerank(self.api_fn.role)
            if env_config.get('llm_transport') != 'remote_gateway':
                # In-process transport calls Bedrock directly from the API.
                self.grant_bedrock_invoke(self.api_fn.role)
        if env_config.get('llm_transport') == 'remote_gateway':
            self.gateway_fn = self._create_gateway_function(
                env_name, gateway_zip, vpc, observability
            )
            self._grant_gateway_permissions(env_name, ingestion_functions or {})
            # Expose the gateway function URL to the API function via env
            gateway_url = self.gateway_fn.add_function_url(
                auth_type=lambda_.FunctionUrlAuthType.AWS_IAM,
                invoke_mode=lambda_.InvokeMode.RESPONSE_STREAM,
            )
            self.api_fn.add_environment('MODEL_GATEWAY_URL', gateway_url.url)

        if bedrock_enabled and self.gateway_fn is not None:
            # The gateway owns the Bedrock chat/embedding calls in this path.
            self.grant_bedrock_invoke(self.gateway_fn.role)

        # Reprocess Lambda (consumes reprocessing queue)
        self.reprocess_fn = self._create_reprocess_function(
            env_name, lambda_zip, messaging, observability
        )

        # Scoped permissions for Aurora, DynamoDB, S3, queues, and workflows
        self._grant_data_permissions(self.execution_role)
        self._grant_messaging_permissions(self.execution_role)
        self._grant_observability_permissions(self.execution_role)
        self._grant_cognito_permissions(self.execution_role)
        self._grant_step_functions_permissions(
            self.execution_role, step_functions, workflow, workflows, state_machine
        )

        # HTTP API from ApiGatewayStack with Cognito authorization
        http_api = getattr(api_gateway, 'http_api', None) if api_gateway is not None else None
        if http_api is None:
            raise ValueError('ApiGatewayStack must be provided to ComputeStack')

        self.http_api = http_api
        self.api = http_api

        user_pool = getattr(auth, 'user_pool', None) if auth is not None else None
        if user_pool is None:
            raise ValueError('AuthStack with user_pool must be provided to ComputeStack')

        # Create JWT authorizer for HTTP API
        issuer_url = f'https://cognito-idp.{self.region}.amazonaws.com/{user_pool.user_pool_id}'
        user_pool_client = getattr(auth, 'user_pool_client', None)
        if user_pool_client is None:
            raise ValueError('AuthStack with user_pool_client must be provided to ComputeStack')
        audience = [user_pool_client.user_pool_client_id]

        self.jwt_authorizer = apigatewayv2_auth.HttpJwtAuthorizer(
            f'JwtAuthorizer{env_name}',
            jwt_issuer=issuer_url,
            jwt_audience=audience,
            authorizer_name=f'finsight-{env_name}-jwt-authorizer',
            identity_source=['$request.header.Authorization'],
        )

        # Create Lambda integration
        lambda_integration = integrations.HttpLambdaIntegration(
            f'ApiLambdaIntegration{env_name}',
            self.api_fn,
        )

        # Add routes with JWT authorizer
        self._add_http_api_routes(lambda_integration, self.jwt_authorizer)

    def _add_http_api_routes(
        self,
        integration: integrations.HttpLambdaIntegration,
        authorizer: apigatewayv2_auth.HttpJwtAuthorizer,
    ) -> None:
        """Add standard routes to the HTTP API."""
        # Public health endpoint (no authorizer)
        self.http_api.add_routes(
            path='/health',
            methods=[apigatewayv2.HttpMethod.GET],
            integration=integration,
        )
        # Public readiness endpoint (no authorizer)
        self.http_api.add_routes(
            path='/ready',
            methods=[apigatewayv2.HttpMethod.GET],
            integration=integration,
        )
        # All other routes require JWT authorization
        self.http_api.add_routes(
            path='/{proxy+}',
            methods=[apigatewayv2.HttpMethod.ANY],
            integration=integration,
            authorizer=authorizer,
        )
        self.http_api.add_routes(
            path='/',
            methods=[apigatewayv2.HttpMethod.ANY],
            integration=integration,
            authorizer=authorizer,
        )

    def _load_env_config(self, env_name: str) -> dict[str, Any]:
        """Load environment configuration."""
        return load_env_config(env_name)

    def _grant_gateway_permissions(
        self,
        env_name: str,
        ingestion_functions: dict[str, lambda_.Function],
    ) -> None:
        """Grant API and ingestion functions permission to invoke the model gateway.

        The gateway Function URL uses AWS_IAM auth which requires BOTH:
        - lambda:InvokeFunctionUrl (with FunctionUrlAuthType condition) for the URL request
        - lambda:InvokeFunction (with InvokedViaFunctionUrl condition) for the underlying invocation

        Identity policy grants alone are insufficient because the FunctionUrlAuthType
        condition is evaluated on policies attached to the gateway function itself.
        We add resource-based permissions (Lambda::Permission) to the gateway with
        both account-root and explicit ingestion role principals.
        """
        # Grant API function permission to invoke the gateway
        self.gateway_fn.grant_invoke(self.api_fn)
        self.api_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=['lambda:InvokeFunctionUrl'],
                resources=[self.gateway_fn.function_arn],
                conditions={
                    'StringEquals': {'lambda:FunctionUrlAuthType': 'AWS_IAM'},
                },
            )
        )

        # Ingestion workers call the gateway for embeddings. Their roles are in a
        # different stack; use a constructed ARN to avoid CloudFormation cycles.
        gateway_fn_arn = Stack.of(self).format_arn(
            service='lambda',
            resource='function',
            resource_name=f'finsight-{env_name}-gateway',
        )
        for ingestion_fn in ingestion_functions.values():
            ingestion_fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=['lambda:InvokeFunction'],
                    resources=[gateway_fn_arn, f'{gateway_fn_arn}:*'],
                )
            )
            ingestion_fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=['lambda:InvokeFunctionUrl'],
                    resources=[gateway_fn_arn],
                    conditions={
                        'StringEquals': {'lambda:FunctionUrlAuthType': 'AWS_IAM'},
                    },
                )
            )

        # Resource-based permissions on the gateway function.
        # Account-root grants provide a baseline; explicit ingestion role grants
        # are required for SigV4 calls from ingestion Lambdas to succeed (HTTP 403
        # observed in prod without them). Use role ARN (deploy-time token) to avoid
        # a CloudFormation cycle from a direct Ref to the ingestion role resource.
        account_root = f'arn:aws:iam::{Stack.of(self).account}:root'
        CfnResource(
            self,
            f'GatewayUrlInvokePermission{env_name}',
            type='AWS::Lambda::Permission',
            properties={
                'Action': 'lambda:InvokeFunctionUrl',
                'FunctionName': self.gateway_fn.function_arn,
                'Principal': account_root,
                'FunctionUrlAuthType': 'AWS_IAM',
            },
        )
        CfnResource(
            self,
            f'GatewayFunctionInvokePermission{env_name}',
            type='AWS::Lambda::Permission',
            properties={
                'Action': 'lambda:InvokeFunction',
                'FunctionName': self.gateway_fn.function_arn,
                'Principal': account_root,
                'InvokedViaFunctionUrl': True,
            },
        )
        # Explicit ingestion role grants (required for SigV4 calls to succeed).
        # AWS::Lambda::Permission Principal must be the ARN string directly,
        # not wrapped in {"AWS": ...} (that format is for IAM policy statements).
        for ingestion_fn in ingestion_functions.values():
            role_arn = ingestion_fn.role.role_arn
            CfnResource(
                self,
                f'GatewayUrlInvokePermissionIngestion{ingestion_fn.node.id}{env_name}',
                type='AWS::Lambda::Permission',
                properties={
                    'Action': 'lambda:InvokeFunctionUrl',
                    'FunctionName': self.gateway_fn.function_arn,
                    'Principal': role_arn,
                    'FunctionUrlAuthType': 'AWS_IAM',
                },
            )
            CfnResource(
                self,
                f'GatewayFunctionInvokePermissionIngestion{ingestion_fn.node.id}{env_name}',
                type='AWS::Lambda::Permission',
                properties={
                    'Action': 'lambda:InvokeFunction',
                    'FunctionName': self.gateway_fn.function_arn,
                    'Principal': role_arn,
                    'InvokedViaFunctionUrl': True,
                },
            )

    def _grant_cognito_permissions(self, role: iam.IRole) -> None:
        """Grant Cognito admin API permissions."""
        user_pool = getattr(self.auth, 'user_pool', None) if self.auth is not None else None
        if user_pool is not None and hasattr(user_pool, 'grant'):
            user_pool.grant(
                role,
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
            )

    def _create_gateway_function(
        self,
        env_name: str,
        gateway_zip: str | None,
        vpc: object | None,
        observability: object | None,
    ) -> lambda_.Function:
        """Create the model-gateway Lambda function (issue #330).

        The gateway runs behind the AWS Lambda Web Adapter layer.
        """
        # Web Adapter layer ARN for x86_64 in us-east-1 (pinned to v30)
        adapter_layer = lambda_.LayerVersion.from_layer_version_arn(
            self,
            f'LambdaWebAdapterLayer{env_name}',
            f'arn:aws:lambda:{self.region}:753240598075:layer:LambdaAdapterLayerX86:30',
        )

        gateway_code = (
            lambda_.Code.from_asset(gateway_zip)
            if gateway_zip
            else lambda_.Code.from_inline(PLACEHOLDER_CODE)
        )
        gateway_role = iam.Role(
            self,
            f'GatewayLambdaExecutionRole{env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    'service-role/AWSLambdaBasicExecutionRole'
                ),
            ],
        )

        master_key_param_name = f'/finsight/{env_name}/model_gateway_master_key'

        gateway_environment: dict[str, str] = {
            'OTLP_ENDPOINT': f'https://xray.{self.region}.amazonaws.com/v1/traces',
            'ENVIRONMENT': _app_environment(env_name),
            'MODEL_GATEWAY_MASTER_KEY_PARAM': master_key_param_name,
            'AWS_LAMBDA_EXEC_WRAPPER': '/opt/bootstrap',
            'AWS_LWA_INVOKE_MODE': 'response_stream',
            'PORT': '8080',
        }

        observability_headers: dict[str, str] = {}
        if observability is not None:
            routing = getattr(observability, 'otlp_routing_headers', None)
            if callable(routing):
                observability_headers = routing()
        if observability_headers:
            gateway_environment['OTLP_HEADERS'] = json.dumps(observability_headers)

        gateway_kwargs: dict[str, object] = {'layers': [adapter_layer]}
        if vpc is not None:
            gateway_kwargs['vpc'] = vpc

        gateway_defaults = self._get_lambda_defaults('gateway')

        gateway_fn = lambda_.Function(
            self,
            f'GatewayFunction{env_name}',
            function_name=f'finsight-{env_name}-gateway',
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler='run.sh',
            code=gateway_code,
            role=gateway_role,
            memory_size=gateway_defaults['memory_mb'],
            timeout=Duration.seconds(gateway_defaults['timeout_seconds']),
            environment=gateway_environment,
            **gateway_kwargs,
        )

        # Gateway also exports spans to X-Ray OTLP, so it needs the same
        # observability permissions as the other Lambda functions.
        self._grant_observability_permissions(gateway_role)

        # Least-privilege read for the master key the gateway fetches at startup
        gateway_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=['ssm:GetParameter'],
                resources=[
                    self.format_arn(
                        service='ssm',
                        resource='parameter',
                        resource_name=master_key_param_name.lstrip('/'),
                    )
                ],
            )
        )

        return gateway_fn

    def _create_reprocess_function(
        self,
        env_name: str,
        lambda_zip: str | None,
        messaging: object | None,
        observability: object | None,
    ) -> lambda_.Function:
        """Create the reprocess Lambda function triggered by SQS reprocessing queue."""
        reprocess_code = (
            lambda_.Code.from_asset(lambda_zip)
            if lambda_zip
            else lambda_.Code.from_inline(PLACEHOLDER_CODE)
        )

        reprocess_role = iam.Role(
            self,
            f'ReprocessLambdaExecutionRole{env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            managed_policies=_execution_policies(self._vpc is not None),
        )

        reprocess_defaults = self._get_lambda_defaults('api')
        reprocess_environment: dict[str, str] = {
            'ENVIRONMENT': _app_environment(env_name),
        }

        observability_headers: dict[str, str] = {}
        if observability is not None:
            routing = getattr(observability, 'otlp_routing_headers', None)
            if callable(routing):
                observability_headers = routing()
        if observability_headers:
            reprocess_environment['OTLP_HEADERS'] = json.dumps(observability_headers)

        lambda_kwargs: dict[str, Any] = {}
        if self._vpc is not None:
            lambda_kwargs['vpc'] = self._vpc

        reprocess_fn = lambda_.Function(
            self,
            f'ReprocessFunction{env_name}',
            function_name=f'finsight-{env_name}-reprocess',
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler='finsight.entrypoints.reprocess.worker.handler',
            code=reprocess_code,
            role=reprocess_role,
            memory_size=reprocess_defaults['memory_mb'],
            timeout=Duration.seconds(reprocess_defaults['timeout_seconds']),
            environment=reprocess_environment,
            **lambda_kwargs,
        )

        self._grant_observability_permissions(reprocess_role)
        self._grant_data_permissions(reprocess_role)
        self._grant_messaging_permissions(reprocess_role)
        self.grant_bedrock_invoke(reprocess_role)

        # Add SQS event source mapping for the reprocessing queue
        if messaging is not None:
            reprocessing_queue = getattr(messaging, 'reprocessing', None)
            if reprocessing_queue is not None:
                reprocess_fn.add_event_source_mapping(
                    f'ReprocessSqsTrigger{env_name}',
                    event_source_arn=reprocessing_queue.queue_arn,
                    batch_size=1,
                    max_batching_window=Duration.seconds(0),
                )

        return reprocess_fn
