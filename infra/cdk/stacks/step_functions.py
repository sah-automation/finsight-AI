"""CDK stack: Step Functions ingestion workflow.

Defines the Step Functions ingestion workflow with one task per ingestion
step. Each task carries bounded retries, a finite timeout, and a catch that
routes failures to the dead-letter queue.
"""

from __future__ import annotations

__all__ = [
    'INGESTION_TASKS',
    'StepFunctionsStack',
]

import json
from typing import Any

from aws_cdk import Duration, Stack
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_stepfunctions as sfn
from constructs import Construct

from stacks.env_config import StepFunctionsSizing, load_lambda_sizing

# One task per named ingestion step. Order matches the ingestion pipeline.
INGESTION_TASKS: tuple[str, ...] = (
    'Scan',
    'ReadRoute',
    'Chunk',
    'Delta',
    'Embed',
    'SaveCommit',
    'CascadeCacheClear',
    'Completion',
)


def _get_retry_options(sizing: StepFunctionsSizing) -> dict[str, Any]:
    return {
        'errors': ['States.ALL'],
        'max_attempts': sizing.max_attempts,
        'interval': Duration.seconds(sizing.interval_seconds),
        'backoff_rate': sizing.backoff_rate,
    }


class StepFunctionsStack(Stack):
    """Step Functions workflow plus its dead-letter target."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        env_name: str,
        messaging: object | None = None,
        vpc: object | None = None,
        data: object | None = None,
        compute: object | None = None,
        env_config: object | None = None,
        ingestion_functions: dict[str, Any] | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.env_name = env_name
        self.ingestion_functions = ingestion_functions or {}

        sfn_config = load_lambda_sizing(env_name).step_functions
        task_timeout = Duration.seconds(sfn_config.task_timeout_seconds)
        dlq_timeout = Duration.seconds(sfn_config.dlq_timeout_seconds)
        retry_options = _get_retry_options(sfn_config)

        # Prefer an injected messaging stack's DLQ; otherwise create one so the
        # stack synthesizes standalone.
        if messaging is not None and getattr(messaging, 'dlq', None) is not None:
            self.dlq = messaging.dlq
        else:
            self.dlq = sqs.Queue(
                self,
                f'Dlq{env_name}',
                queue_name=f'finsight-{env_name}-dlq',
            )

        # Build the state machine definition with step field injection.
        # Uses DefinitionSubstitutions for FunctionName to avoid CDK token
        # serialization issues. The Parameters include step (static) and state (JSONPath)
        # directly, which the Lambda worker handles by merging state into the event.
        definition_body, substitutions = self._build_definition_with_substitutions(
            env_name, task_timeout, dlq_timeout, retry_options
        )

        # Add DLQ substitution
        substitutions['DLQ_URL'] = self.dlq.queue_url

        self.state_machine = sfn.StateMachine(
            self,
            f'IngestionStateMachine{env_name}',
            state_machine_name=f'finsight-{env_name}-ingestion',
            definition_body=definition_body,
            definition_substitutions=substitutions,
        )

        # Grant the state machine permission to invoke the ingestion Lambda functions
        if ingestion_functions is not None:
            for fn in ingestion_functions.values():
                if hasattr(fn, 'grant_invoke'):
                    fn.grant_invoke(self.state_machine)

        # Allow Catch -> DeadLetter task to enqueue failed workflow payloads.
        if hasattr(self.dlq, 'grant_send_messages'):
            self.dlq.grant_send_messages(self.state_machine)

        # Attribute aliases for tests/consumers.
        self.step_function = self.state_machine
        self.stateMachine = self.state_machine
        self.ingestion_state_machine = self.state_machine

    def _build_definition_with_substitutions(
        self,
        env_name: str,
        task_timeout: Duration,
        dlq_timeout: Duration,
        retry_options: dict[str, Any],
    ) -> tuple[sfn.DefinitionBody, dict[str, Any]]:
        """Build the state machine definition using DefinitionSubstitutions for FunctionName.

        The Parameters include:
        - FunctionName: substitution placeholder (resolved via DefinitionSubstitutions)
        - Payload.step: static step name
        - Payload.state.$: JSONPath to the entire workflow state

        The Lambda worker extracts the step field and merges the state into the event.

        ``Payload`` is required: for the optimized ``lambda:invoke`` integration
        Step Functions validates Parameters against the Lambda Invoke API and
        rejects any other field (``The field "step" is not supported ... at
        /States/<name>/Parameters``), so the worker payload cannot sit at the
        top level.
        """
        states: dict[str, Any] = {}
        substitutions: dict[str, Any] = {}

        retry_config = {
            'ErrorEquals': ['States.ALL'],
            'MaxAttempts': retry_options['max_attempts'],
            'IntervalSeconds': retry_options['interval'].to_seconds(),
            'BackoffRate': retry_options['backoff_rate'],
        }
        catch_config = {
            'ErrorEquals': ['States.ALL'],
            'Next': 'DeadLetter',
            'ResultPath': '$.error',
        }

        for index, name in enumerate(INGESTION_TASKS):
            # Create a substitution key for this task's FunctionName
            fn_key = f'{name}FunctionArn'

            if self.ingestion_functions is not None and name in self.ingestion_functions:
                # Use the actual Lambda function reference
                lambda_fn = self.ingestion_functions[name]
                substitutions[fn_key] = lambda_fn.function_arn
            else:
                # Fall back to naming convention
                substitutions[fn_key] = (
                    f'arn:aws:lambda:${{AWS::Region}}:${{AWS::AccountId}}:function:finsight-{env_name}-{name.lower()}'
                )

            state: dict[str, Any] = {
                'Type': 'Task',
                'Resource': 'arn:aws:states:::lambda:invoke',
                'Parameters': {
                    # Use substitution placeholder for FunctionName
                    'FunctionName': f'${{{fn_key}}}',
                    # Static step name, JSONPath to state, and retry count.
                    # Worker merges state into event and uses retry_count to decide
                    # whether to mark version failed on non-permanent errors.
                    'Payload': {
                        'step': name,
                        'state.$': '$',
                        'retry_count.$': '$$.State.RetryCount',
                    },
                },
                # lambda:invoke returns {ExecutedVersion, Payload, StatusCode};
                # hand the worker's response to the next step unchanged.
                'OutputPath': '$.Payload',
                'TimeoutSeconds': task_timeout.to_seconds(),
                'Retry': [retry_config],
                'Catch': [catch_config],
            }
            if index + 1 < len(INGESTION_TASKS):
                state['Next'] = INGESTION_TASKS[index + 1]
            else:
                state['Next'] = 'Succeeded'
            states[name] = state

        states['Succeeded'] = {'Type': 'Succeed'}
        states['DeadLetter'] = {
            'Type': 'Task',
            'Resource': 'arn:aws:states:::sqs:sendMessage',
            'Parameters': {
                'QueueUrl': '${DLQ_URL}',
                'MessageBody.$': '$',
            },
            'TimeoutSeconds': dlq_timeout.to_seconds(),
            'Retry': [retry_config],
            'End': True,
        }

        definition = {'StartAt': INGESTION_TASKS[0], 'States': states}
        return sfn.DefinitionBody.from_string(json.dumps(definition)), substitutions


# Backwards/alternate naming aliases.
StepFunctions = StepFunctionsStack
WorkflowStack = StepFunctionsStack
Workflow = StepFunctionsStack
IngestionStack = StepFunctionsStack
IngestionWorkflowStack = StepFunctionsStack
OrchestrationStack = StepFunctionsStack
StateMachineStack = StepFunctionsStack
PipelineStack = StepFunctionsStack
