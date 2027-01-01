# Reprocess Entrypoint

Lambda function for reprocessing documents with ordered blocks and chunk highlights.

## Trigger

SQS queue: `finsight-prod-reprocessing`

## Message Format

```json
{
  "company_ids": "all" | "company-id-1,company-id-2",
  "delta_tracking": false,
  "sync": false,
  "priority": "low",
  "batch_size": 3
}
```

## Handler

`finsight.entrypoints.reprocess.worker.handler`

## Dependencies

- `finsight.composition.build_container`
- `finsight.core.config.load_config`
- `finsight.application.reprocess.use_case.ReprocessUseCase`
