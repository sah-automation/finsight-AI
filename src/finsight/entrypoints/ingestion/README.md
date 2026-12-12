# Ingestion Worker Entrypoint

This package contains the AWS Lambda handler for the ingestion step workers.

## Handler

The `handler` function in `worker.py` is the Lambda entrypoint invoked by Step Functions
for each ingestion task (Scan, ReadRoute, Chunk, Delta, Embed, SaveCommit,
CascadeCacheClear, Completion).

All 8 Step Functions tasks use the same Lambda code bundle (`ingestion.zip`) and
the same handler. The handler determines which step to execute by reading the
`step` field from the event payload (which is the full Step Functions state).

## Architecture

```
SQS (ingestion queue)
    │
    ▼
Lambda (ingestion-starter) ──► Step Functions (finsight-{env}-ingestion)
    │
    ├─► Lambda (finsight-{env}-scan) ──────► ScanWorker
    ├─► Lambda (finsight-{env}-readroute) ─► ReadStep
    ├─► Lambda (finsight-{env}-chunk) ─────► ChunkStep
    ├─► Lambda (finsight-{env}-delta) ─────► DeltaStep
    ├─► Lambda (finsight-{env}-embed) ─────► EmbedStep
    ├─► Lambda (finsight-{env}-savecommit) ► SaveStep
    ├─► Lambda (finsight-{env}-cascadecacheclear) ► CacheStep
    └─► Lambda (finsight-{env}-completion) ──► CacheStep (alias)
```

## Configuration

The Lambda functions receive configuration via environment variables wired by CDK:

- `OTLP_ENDPOINT` - CloudWatch Logs OTLP endpoint for tracing
- `OTLP_HEADERS` - JSON-encoded routing headers for OTLP
- `ENVIRONMENT` - Config environment (development/test/staging/production)
- `DOCUMENTS_BUCKET`, `INGESTION_QUEUE_URL`, etc. - Config substitution variables

## Testing

The handler can be tested locally by invoking it with a test event:

```python
from finsight.entrypoints.ingestion.worker import handler

event = {
    'step': 'ReadRoute',
    'company_id': 'test-company',
    'document_id': 'test-doc',
    'version_id': 'test-version',
    'key': 'test-company/documents/test-doc/versions/test-version/source.pdf',
}
result = handler(event, None)
```

