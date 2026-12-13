from aws_cdk import Duration, Stack
from aws_cdk import aws_sqs as sqs
from constructs import Construct

from stacks.env_config import load_lambda_sizing


class MessagingStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, env_name: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Lambda rejects MaximumRetryAttempts on SQS event source mappings, so
        # the ingestion trigger's retry budget is applied here as maxReceiveCount.
        ingestion_max_receive_count = load_lambda_sizing(env_name).sqs_trigger.max_receive_count

        self.dlq = sqs.Queue(
            self,
            f'Dlq{env_name}',
            queue_name=f'finsight-{env_name}-dlq',
        )
        self.ingestion = sqs.Queue(
            self,
            f'IngestionQueue{env_name}',
            queue_name=f'finsight-{env_name}-ingestion',
            dead_letter_queue=sqs.DeadLetterQueue(
                max_receive_count=ingestion_max_receive_count, queue=self.dlq
            ),
            visibility_timeout=Duration.minutes(15),
        )
        self.reprocessing = sqs.Queue(
            self,
            f'ReprocessingQueue{env_name}',
            queue_name=f'finsight-{env_name}-reprocessing',
            dead_letter_queue=sqs.DeadLetterQueue(max_receive_count=5, queue=self.dlq),
            visibility_timeout=Duration.minutes(15),
        )
        self.reports = sqs.Queue(
            self,
            f'ReportsQueue{env_name}',
            queue_name=f'finsight-{env_name}-reports',
            dead_letter_queue=sqs.DeadLetterQueue(max_receive_count=5, queue=self.dlq),
            visibility_timeout=Duration.minutes(30),
        )
