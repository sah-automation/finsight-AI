"""Synthesis tests for the ingestion compute stack (issue #500).

The stack creates the Step Functions worker Lambdas and the SQS starter that
starts one execution per ingestion message. These tests inspect the
synthesized templates only; they never create AWS resources.

Deploy #130 failed with ``Unsupported MaximumRetryAttempts parameter for given
event source mapping type``: ``retry_attempts`` became
``MaximumRetryAttempts`` on an SQS event source mapping, which Lambda only
supports for stream sources. SQS retries are governed by the queue's redrive
policy (``maxReceiveCount``) instead.
"""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk.assertions import Template
from stacks.auth import AuthStack
from stacks.data import DataStack
from stacks.env_config import load_envs, load_lambda_sizing
from stacks.ingestion_compute import IngestionComputeStack
from stacks.messaging import MessagingStack
from stacks.network import NetworkStack
from stacks.observability import ObservabilityStack
from stacks.step_functions import INGESTION_TASKS

_ENV = cdk.Environment(account='123456789012', region='us-east-1')


def _stacks(env_name: str = 'dev') -> tuple[Template, Template]:
    """Synthesize the messaging and ingestion-compute stacks like ``app.py``."""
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
    ingestion = IngestionComputeStack(
        app,
        f'FinSight-{env_name}-IngestionCompute',
        env=_ENV,
        env_name=env_name,
        vpc=network.vpc,
        data=data,
        messaging=messaging,
        auth=auth,
        observability=observability,
    )
    return Template.from_stack(messaging), Template.from_stack(ingestion)


def test_ingestion_queue_trigger_exists() -> None:
    _, ingestion = _stacks()

    mappings = ingestion.find_resources('AWS::Lambda::EventSourceMapping')
    assert len(mappings) == 1, sorted(mappings)


def test_sqs_trigger_does_not_set_maximum_retry_attempts() -> None:
    """Lambda rejects MaximumRetryAttempts on SQS event source mappings."""
    _, ingestion = _stacks()

    mapping = next(iter(ingestion.find_resources('AWS::Lambda::EventSourceMapping').values()))
    properties = mapping['Properties']
    assert 'MaximumRetryAttempts' not in properties, properties
    # Batch size still comes from the reviewed config.
    assert properties['BatchSize'] == load_lambda_sizing('dev').sqs_trigger.batch_size


def test_ingestion_queue_redrive_policy_uses_configured_max_receive_count() -> None:
    """SQS applies the retry budget through the queue redrive policy."""
    messaging, _ = _stacks()

    queues = {
        name: resource
        for name, resource in messaging.find_resources('AWS::SQS::Queue').items()
        if 'IngestionQueue' in name
    }
    assert len(queues) == 1, sorted(queues)
    queue = next(iter(queues.values()))
    redrive = queue['Properties']['RedrivePolicy']
    assert redrive['maxReceiveCount'] == load_lambda_sizing('dev').sqs_trigger.max_receive_count
    assert redrive['deadLetterTargetArn']


def test_ingestion_lambdas_receive_the_documents_bucket_for_durable_state() -> None:
    """Step handoff persists artifacts under DOCUMENTS_BUCKET (issue #513)."""
    _, ingestion = _stacks()

    functions = ingestion.find_resources('AWS::Lambda::Function')
    task_functions = {
        name: resource
        for name, resource in functions.items()
        if any(
            marker in name
            for marker in (
                'IngestionScanFunction',
                'IngestionReadRouteFunction',
                'IngestionChunkFunction',
                'IngestionDeltaFunction',
                'IngestionEmbedFunction',
                'IngestionSaveCommitFunction',
                'IngestionCascadeCacheClearFunction',
                'IngestionCompletionFunction',
            )
        )
    }
    # One task per INGESTION_TASKS entry
    assert len(task_functions) == len(INGESTION_TASKS), sorted(task_functions)
    for name, resource in task_functions.items():
        variables = resource['Properties']['Environment']['Variables']
        assert 'DOCUMENTS_BUCKET' in variables, name
        assert variables['DOCUMENTS_BUCKET'], name


def test_ingestion_task_lambda_handler_uses_python_module_dot_notation() -> None:
    """Lambda Python handlers use module.function, not module:function."""
    _, ingestion = _stacks()

    functions = ingestion.find_resources('AWS::Lambda::Function')
    task_functions = {
        name: resource
        for name, resource in functions.items()
        if any(
            marker in name
            for marker in (
                'IngestionScanFunction',
                'IngestionReadRouteFunction',
                'IngestionChunkFunction',
                'IngestionDeltaFunction',
                'IngestionEmbedFunction',
                'IngestionSaveCommitFunction',
                'IngestionCascadeCacheClearFunction',
                'IngestionCompletionFunction',
            )
        )
    }
    assert len(task_functions) == len(INGESTION_TASKS), sorted(task_functions)
    for name, resource in task_functions.items():
        assert (
            resource['Properties']['Handler'] == 'finsight.entrypoints.ingestion.worker.handler'
        ), name


def test_ingestion_lambdas_can_call_textract_for_ocr_fallback() -> None:
    """The configured Tesseract reader may fall back to Textract (issue #570)."""
    _, ingestion = _stacks()

    actions: set[str] = set()
    for policy in ingestion.find_resources('AWS::IAM::Policy').values():
        statements = policy['Properties']['PolicyDocument']['Statement']
        if isinstance(statements, dict):
            statements = [statements]
        for statement in statements:
            statement_actions = statement.get('Action', [])
            if isinstance(statement_actions, str):
                statement_actions = [statement_actions]
            actions.update(statement_actions)

    assert {
        'textract:AnalyzeDocument',
        'textract:StartDocumentAnalysis',
        'textract:GetDocumentAnalysis',
    } <= actions


def test_ingestion_lambdas_receive_cognito_config_for_loader() -> None:
    """The config loader resolves Cognito placeholders in every worker."""
    _, ingestion = _stacks()

    functions = ingestion.find_resources('AWS::Lambda::Function')
    task_functions = {
        name: resource
        for name, resource in functions.items()
        if any(
            marker in name
            for marker in (
                'IngestionScanFunction',
                'IngestionReadRouteFunction',
                'IngestionChunkFunction',
                'IngestionDeltaFunction',
                'IngestionEmbedFunction',
                'IngestionSaveCommitFunction',
                'IngestionCascadeCacheClearFunction',
                'IngestionCompletionFunction',
            )
        )
    }
    assert len(task_functions) == len(INGESTION_TASKS), sorted(task_functions)
    for name, resource in task_functions.items():
        variables = resource['Properties']['Environment']['Variables']
        assert variables['COGNITO_USER_POOL_ID'], name
        assert variables['COGNITO_CLIENT_ID'], name
