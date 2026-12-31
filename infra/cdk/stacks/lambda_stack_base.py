"""Shared base class for Lambda function stacks.

Provides common wiring for Lambda functions: execution role, environment variables
(OTLP, config substitution), and scoped permissions (Aurora, DynamoDB, S3, SQS,
Step Functions, Observability).

Both ComputeStack and IngestionComputeStack inherit from this base to avoid
duplication.
"""

from __future__ import annotations

import json
from typing import Any

from aws_cdk import Duration, Stack
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_s3 as s3
from constructs import Construct

from stacks.env_config import load_billing_export_bucket, load_env_config, load_lambda_sizing


def _app_environment(env_name: str) -> str:
    """Map a CDK environment name (dev/prod) to the loader's ENVIRONMENT value."""
    environment = load_env_config(env_name).get('environment')
    if not isinstance(environment, str) or not environment:
        raise ValueError(f'Environment {env_name!r} is missing an "environment" value')
    return environment


def _execution_policies(has_vpc: bool) -> list[iam.IManagedPolicy]:
    """Basic execution is always needed; VPC access only when attached."""
    policies: list[iam.IManagedPolicy] = [
        iam.ManagedPolicy.from_aws_managed_policy_name('service-role/AWSLambdaBasicExecutionRole'),
    ]
    if has_vpc:
        policies.insert(
            0,
            iam.ManagedPolicy.from_aws_managed_policy_name(
                'service-role/AWSLambdaVPCAccessExecutionRole'
            ),
        )
    return policies


class LambdaStackBase(Stack):
    """Base class for stacks that create Lambda functions with common wiring."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        env_name: str,
        vpc: object = None,
        data: object = None,
        messaging: object = None,
        auth: object = None,
        observability: object = None,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.env_name = env_name
        self.observability = observability
        self._lambda_sizing = load_lambda_sizing(env_name)

        # Basic execution role. Least privilege is tightened by subclasses.
        self.execution_role = iam.Role(
            self,
            f'LambdaExecutionRole{env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            managed_policies=_execution_policies(vpc is not None),
        )

        self._vpc = vpc
        self._data = data
        self._messaging = messaging
        self._auth = auth
        self._billing_bucket: s3.IBucket | None = None

        # Common environment variables for all Lambda functions
        self.common_environment = self._build_common_environment()

    def _build_common_environment(self) -> dict[str, str]:
        """Build environment variables shared by all Lambda functions."""
        environment: dict[str, str] = {
            # Spans go to the X-Ray OTLP traces endpoint; SigV4-signed by the
            # exporter adapter (service xray). The routing headers below store
            # the spans in the custom Observability log group (issue #501).
            'OTLP_ENDPOINT': f'https://xray.{self.region}.amazonaws.com/v1/traces',
            'ENVIRONMENT': _app_environment(self.env_name),
            'BILLING_EXPORT_BUCKET': load_billing_export_bucket(self.env_name),
        }

        # OTLP routing headers from Observability stack
        observability_headers: dict[str, str] = {}
        if self.observability is not None:
            routing = getattr(self.observability, 'otlp_routing_headers', None)
            if callable(routing):
                observability_headers = routing()
        if observability_headers:
            # The config loader substitutes OTLP_HEADERS into a dict, so the
            # value must be JSON, not comma-separated key=value pairs.
            environment['OTLP_HEADERS'] = json.dumps(observability_headers)

        # Application config substitution from sibling stacks
        environment.update(self._app_config_environment())

        return environment

    def _app_config_environment(self) -> dict[str, str]:
        """Resolve config-loader substitution vars from sibling stacks."""
        environment: dict[str, str] = {}

        def _resolve(owner: object, name: str, resolve: Any) -> str:
            construct = getattr(owner, name, None)
            if construct is None:
                if owner is None:
                    return ''
                raise ValueError(
                    f'{owner.__class__.__name__} must expose {name!r} for Lambda env wiring'
                )
            return str(resolve(construct))

        if self._data is not None:
            environment['DOCUMENTS_BUCKET'] = _resolve(
                self._data, 'documents_bucket', lambda b: b.bucket_name
            )
            environment['REPORTS_BUCKET'] = _resolve(
                self._data, 'reports_bucket', lambda b: b.bucket_name
            )
            environment['BACKUPS_BUCKET'] = _resolve(
                self._data, 'backups_bucket', lambda b: b.bucket_name
            )
            environment['METERING_TABLE'] = _resolve(self._data, 'metering', lambda t: t.table_name)
            environment['ANSWER_CACHE_TABLE'] = _resolve(
                self._data, 'answer_cache', lambda t: t.table_name
            )
            environment['ROLE_CACHE_TABLE'] = _resolve(
                self._data, 'role_cache', lambda t: t.table_name
            )

        if self._messaging is not None:
            environment['INGESTION_QUEUE_URL'] = _resolve(
                self._messaging, 'ingestion', lambda q: q.queue_url
            )
            environment['REPROCESSING_QUEUE_URL'] = _resolve(
                self._messaging, 'reprocessing', lambda q: q.queue_url
            )
            environment['REPORTS_QUEUE_URL'] = _resolve(
                self._messaging, 'reports', lambda q: q.queue_url
            )
            environment['DLQ_URL'] = _resolve(self._messaging, 'dlq', lambda q: q.queue_url)

        if self._auth is not None:
            environment['COGNITO_USER_POOL_ID'] = _resolve(
                self._auth, 'user_pool', lambda p: p.user_pool_id
            )
            environment['COGNITO_CLIENT_ID'] = _resolve(
                self._auth, 'user_pool_client', lambda c: c.user_pool_client_id
            )

        return environment

    def _grant_observability_permissions(self, role: iam.IRole) -> None:
        """Grant the runtime role access to the Observability trace path.

        Spans are exported to the X-Ray OTLP traces endpoint (SigV4 service
        ``xray``) which writes them to the custom Observability log group, so
        the role needs both ``xray:PutTraceSegments`` and write access to the
        log group (issue #501).
        """
        log_group = getattr(self.observability, 'log_group', None) if self.observability else None
        if log_group is not None and hasattr(log_group, 'grant_write'):
            log_group.grant_write(role)
        role.add_to_policy(
            iam.PolicyStatement(
                actions=['xray:PutTraceSegments'],
                resources=['*'],
            )
        )

    def _grant_data_permissions(self, role: iam.IRole) -> None:
        """Grant permissions for Aurora, DynamoDB tables, and S3 buckets."""
        if self._data is None:
            return

        # Aurora cluster
        cluster = (
            getattr(self._data, 'cluster', None)
            or getattr(self._data, 'source_of_truth', None)
            or getattr(self._data, 'aurora_cluster', None)
            or getattr(self._data, 'aurora', None)
        )
        if cluster is not None and hasattr(cluster, 'grant_connect'):
            cluster.grant_connect(role, 'finsight')

        # DynamoDB tables
        table_attrs = (
            'answer_cache',
            'role_cache',
            'metering',
            'job_progress',
            'sessions',
            'chat_history',
            'chat_threads',
            'jobs',
            'documents',
        )
        for attr in table_attrs:
            table = getattr(self._data, attr, None)
            if table is not None and hasattr(table, 'grant_read_write_data'):
                table.grant_read_write_data(role)

        # S3 buckets
        bucket_attrs = (
            'documents_bucket',
            'reports_bucket',
            'backups_bucket',
            'artifacts_bucket',
            'uploads_bucket',
        )
        for attr in bucket_attrs:
            bucket = getattr(self._data, attr, None)
            if bucket is not None and hasattr(bucket, 'grant_read_write'):
                bucket.grant_read_write(role)

        # Read-only access to the external billing export bucket (cached to avoid
        # duplicate construct IDs when called multiple times per stack)
        if self._billing_bucket is None:
            self._billing_bucket = s3.Bucket.from_bucket_name(
                self,
                f'BillingExportBucket{self.env_name}',
                load_billing_export_bucket(self.env_name),
            )
        self._billing_bucket.grant_read(role)

    def _grant_messaging_permissions(self, role: iam.IRole) -> None:
        """Grant permissions for SQS queues."""
        if self._messaging is None:
            return

        queue_attrs = (
            'ingestion',
            'reprocessing',
            'reports',
            'dlq',
            'ingestion_queue',
            'reprocessing_queue',
            'reports_queue',
            'dead_letter_queue',
        )
        for attr in queue_attrs:
            queue = getattr(self._messaging, attr, None)
            if queue is not None:
                if hasattr(queue, 'grant_send_messages'):
                    queue.grant_send_messages(role)
                if hasattr(queue, 'grant_consume_messages'):
                    queue.grant_consume_messages(role)

    def _grant_step_functions_permissions(self, role: iam.IRole, *candidates: object) -> None:
        """Grant permissions to start Step Functions executions."""
        for candidate in candidates:
            state_machine = None
            if candidate is not None:
                state_machine = (
                    getattr(candidate, 'state_machine', None)
                    or getattr(candidate, 'step_function', None)
                    or getattr(candidate, 'stateMachine', None)
                    or getattr(candidate, 'ingestion_state_machine', None)
                    or candidate
                )
            if state_machine is not None and hasattr(state_machine, 'grant_start_execution'):
                state_machine.grant_start_execution(role)

    def _create_lambda_function(
        self,
        construct_id: str,
        function_name: str,
        handler: str,
        code: lambda_.Code,
        memory_size: int | None = None,
        timeout: Duration | None = None,
        config_key: str | None = None,
        **kwargs: Any,
    ) -> lambda_.Function:
        """Create a Lambda function with common wiring.

        If memory_size or timeout are not provided, they are read from the
        lambda config using config_key (e.g., 'api', 'ingestion', 'gateway',
        'ingestion_starter'). Falls back to sensible defaults if config is missing.
        """
        # Resolve memory and timeout from config if not explicitly provided
        if memory_size is None or timeout is None:
            defaults = self._get_lambda_defaults(config_key)
            if memory_size is None:
                memory_size = defaults['memory_mb']
            if timeout is None:
                timeout = Duration.seconds(defaults['timeout_seconds'])

        lambda_kwargs: dict[str, Any] = {}
        if self._vpc is not None:
            lambda_kwargs['vpc'] = self._vpc

        return lambda_.Function(
            self,
            construct_id,
            function_name=function_name,
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler=handler,
            code=code,
            role=self.execution_role,
            memory_size=memory_size,
            timeout=timeout,
            environment=self.common_environment,
            **lambda_kwargs,
            **kwargs,
        )

    def bedrock_model_resources(self) -> list[str]:
        """Return Bedrock model ARNs for least-privilege grants.

        On-demand foundation models live in the (empty-account) ARN space, and
        cross-region inference profiles route to the optimal region's
        foundation-model ARN — litellm resolves the profile client-side and
        the data-plane call carries that resolved ARN (prod denial on
        ``us-east-2::foundation-model/anthropic.claude-sonnet-5-5``, Dec
        2026) — so foundation-model grants span every region. Inference
        profiles stay in-region.
        """
        return [
            f'arn:{self.partition}:bedrock:*::foundation-model/*',
            f'arn:{self.partition}:bedrock:{self.region}:{self.account}:inference-profile/*',
        ]

    def grant_bedrock_invoke(self, role: iam.IRole) -> None:
        """Allow a Lambda role to run Bedrock chat completions and embeddings."""
        role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    'bedrock:InvokeModel',
                    'bedrock:InvokeModelWithResponseStream',
                ],
                resources=self.bedrock_model_resources(),
            )
        )

    def grant_bedrock_rerank(self, role: iam.IRole) -> None:
        """Allow a Lambda role to call the Bedrock rerank API.

        The Rerank API requires these grants (AWS "Permissions for reranking in
        Amazon Bedrock"):

        * ``bedrock:Rerank`` on ``*`` — the action does not accept
          foundation-model ARN scoping (prod AccessDenied on ``bedrock:Rerank``
          despite an ARN-scoped allow, Dec 2026).
        * ``bedrock:InvokeModel`` — the service invokes the reranker model on
          the caller's behalf; the grant uses the same model resources as
          :meth:`grant_bedrock_invoke` (the API role makes no other Bedrock
          calls; the docs permit the wildcard).
        * ``aws-marketplace:Subscribe`` / ``ViewSubscriptions`` on ``*`` — the
          configured reranker (Cohere Rerank) is an AWS Marketplace model.
          Bedrock creates the subscription automatically on first invoke, but
          only if the calling role can perform these actions (prod
          ValidationException "Model access is denied due to ...
          aws-marketplace:ViewSubscriptions, aws-marketplace:Subscribe", Dec
          2026; AWS re:Post "Resolve AWS Marketplace permission errors in
          Bedrock"). Marketplace actions do not accept resource-level scoping.
        """
        role.add_to_policy(
            iam.PolicyStatement(
                actions=['bedrock:Rerank'],
                resources=['*'],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                actions=['bedrock:InvokeModel'],
                resources=self.bedrock_model_resources(),
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    'aws-marketplace:Subscribe',
                    'aws-marketplace:ViewSubscriptions',
                ],
                resources=['*'],
            )
        )

    def _get_lambda_defaults(self, config_key: str | None) -> dict[str, int]:
        """Return the configured memory and timeout for a Lambda function type."""
        if config_key is None:
            raise ValueError('config_key is required; Lambda sizing comes from env config')
        sizing = getattr(self._lambda_sizing, config_key, None)
        if sizing is None:
            raise ValueError(
                f'No Lambda sizing configured for {config_key!r}; '
                f'add it under lambda.{config_key} in envs.yaml'
            )
        return {'memory_mb': sizing.memory_mb, 'timeout_seconds': sizing.timeout_seconds}
