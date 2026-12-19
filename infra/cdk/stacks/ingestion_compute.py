"""Ingestion Compute stack: Lambda functions for Step Functions ingestion tasks.

Creates 8 Lambda functions (one per INGESTION_TASKS) that serve as the
workers for the Step Functions ingestion workflow. Each Lambda uses the same
code bundle (ingestion.zip) but with a different handler that dispatches to
the appropriate step worker.

The StepFunctionsStack expects Lambda functions named:
- finsight-{env}-scan
- finsight-{env}-read
- finsight-{env}-chunk
- finsight-{env}-delta
- finsight-{env}-embed
- finsight-{env}-save
- finsight-{env}-cascade
- finsight-{env}-cache

This stack creates those functions and grants them the necessary permissions.
"""

from __future__ import annotations

from aws_cdk import Duration
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from constructs import Construct

from stacks.lambda_stack_base import LambdaStackBase

PLACEHOLDER_CODE = """\
def handler(event, context):
    raise RuntimeError('build dist/lambda/ingestion.zip before deploying')
"""


class IngestionComputeStack(LambdaStackBase):
    """Lambda functions for Step Functions ingestion tasks."""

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
        ingestion_zip: str | None = None,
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

        zip_path = ingestion_zip
        code = (
            lambda_.Code.from_asset(zip_path)
            if zip_path
            else lambda_.Code.from_inline(PLACEHOLDER_CODE)
        )

        # Map of Step Functions task names to function name suffixes and worker keys
        # The suffix becomes part of the function name: finsight-{env}-{suffix}
        # The worker key maps to the container's step_functions_worker_set
        task_configs = [
            ('Scan', 'scan', 'scan'),
            ('ReadRoute', 'read', 'read'),
            ('Chunk', 'chunk', 'chunk'),
            ('Delta', 'delta', 'delta'),
            ('Embed', 'embed', 'embed'),
            ('SaveCommit', 'save', 'save'),
            ('CascadeCacheClear', 'cascade', 'cascade'),
            ('Completion', 'cache', 'cache'),
        ]

        # Create the 8 ingestion Lambda functions
        self.ingestion_functions: dict[str, lambda_.Function] = {}

        for task_name, func_suffix, _worker_key in task_configs:
            fn = self._create_lambda_function(
                construct_id=f'Ingestion{task_name}Function{env_name}',
                function_name=f'finsight-{env_name}-{func_suffix}',
                handler='finsight.entrypoints.ingestion.worker.handler',
                code=code,
                config_key='ingestion',
            )
            self.ingestion_functions[task_name] = fn

        # Grant scoped permissions using base class methods
        self._grant_data_permissions(self.execution_role)
        self._grant_messaging_permissions(self.execution_role)
        self._grant_observability_permissions(self.execution_role)
        self._grant_textract_permissions()

        # Create SQS event source mapping to trigger Step Functions
        self._create_sqs_trigger(messaging, data)

    def _grant_textract_permissions(self) -> None:
        """Allow the pilot Tesseract reader to fall back to Textract on scans."""
        self.execution_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    'textract:AnalyzeDocument',
                    'textract:StartDocumentAnalysis',
                    'textract:GetDocumentAnalysis',
                ],
                resources=['*'],
            )
        )

    def _create_sqs_trigger(self, messaging: object, data: object = None) -> None:
        """Create SQS event source mapping that triggers Step Functions execution.

        When a message arrives on the ingestion queue, this starter Lambda
        starts a Step Functions execution with the message as input.
        """
        if messaging is None:
            return

        ingestion_queue = getattr(messaging, 'ingestion', None)
        if ingestion_queue is None:
            return

        # The state machine ARN follows the naming convention
        state_machine_arn = (
            f'arn:aws:states:{self.region}:{self.account}:'
            f'stateMachine:finsight-{self.env_name}-ingestion'
        )

        # Create a starter Lambda that starts the Step Functions execution
        starter_role = iam.Role(
            self,
            f'IngestionStarterRole{self.env_name}',
            assumed_by=iam.ServicePrincipal('lambda.amazonaws.com'),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    'service-role/AWSLambdaBasicExecutionRole'
                )
            ],
        )

        # Grant permission to start Step Functions execution
        starter_role.add_to_policy(
            iam.PolicyStatement(
                actions=['states:StartExecution'],
                resources=[state_machine_arn],
            )
        )

        # Grant permission to consume from the ingestion queue
        ingestion_queue.grant_consume_messages(starter_role)

        starter_code = lambda_.Code.from_inline("""
import json
import os
import boto3

sfn = boto3.client('stepfunctions')
STATE_MACHINE_ARN = os.environ['STATE_MACHINE_ARN']

def handler(event, context):
    for record in event['Records']:
        # Parse the SQS message body
        body = record['body']
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = {'body': body}

        # Start Step Functions execution
        sfn.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            input=json.dumps(payload)
        )
    return {'statusCode': 200}
""")

        # Get starter Lambda defaults from config
        starter_defaults = self._get_lambda_defaults('ingestion_starter')

        starter_fn = lambda_.Function(
            self,
            f'IngestionStarterFunction{self.env_name}',
            function_name=f'finsight-{self.env_name}-ingestion-starter',
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler='index.handler',
            code=starter_code,
            role=starter_role,
            memory_size=starter_defaults['memory_mb'],
            timeout=Duration.seconds(starter_defaults['timeout_seconds']),
            environment={
                'STATE_MACHINE_ARN': state_machine_arn,
            },
        )

        # Get SQS trigger config from the typed lambda sizing section
        sqs_trigger = self._lambda_sizing.sqs_trigger

        # Create event source mapping from SQS to the starter Lambda.
        # No retry_attempts here: Lambda rejects MaximumRetryAttempts for SQS
        # sources ("Unsupported MaximumRetryAttempts parameter for given event
        # source mapping type", deploy #130). Failed messages are redelivered
        # per the ingestion queue's redrive policy (maxReceiveCount) and then
        # land in the DLQ; the Step Functions workflow owns step-level retries.
        lambda_.EventSourceMapping(
            self,
            f'IngestionSqsTrigger{self.env_name}',
            event_source_arn=ingestion_queue.queue_arn,
            target=starter_fn,
            batch_size=sqs_trigger.batch_size,
            max_batching_window=Duration.seconds(sqs_trigger.max_batching_window_seconds),
        )
