# ADR-0006: Trace spans flow to AWS over OTLP into CloudWatch Logs

## Status

Accepted

## Context

The five degradation alarms required by `CODING_STANDARDS.md` section 15
(fallback model 3 used, reranker down, embedding retries exceeded, job in
retry list, role cache stale) already exist as CloudWatch metric filters and
alarms in `infra/cdk/stacks/observability.py`. Their filter patterns match
structured JSON paths — `$.span.attributes.*` and the same fields at the top
level of a log record. Until observability was wired (#276), those filters
matched no real log shape: tracing spans lived in an in-memory list and OTel
dependencies were declared but never used.

The AWS-native path research (#271) compared four options: an ADOT Lambda
layer exporting to X-Ray, OTLP into CloudWatch Logs, an ADOT collector sidecar
(not Lambda-native), and a self-hosted Grafana Tempo stack. Constraints: AWS
infrastructure as code (ADR-0002), zero paid services, and no redesign of the
existing alarms.

## Decision

Spans are exported with **OTLP to the CloudWatch Logs OTLP endpoint**:

- The endpoint is `https://logs.{region}.amazonaws.com/v1/logs`, with the
  region taken from the CDK stack. No account or region is hard-coded
  (ADR-0002).
- `ComputeStack` gives the Lambda `OTLP_ENDPOINT` and `ENVIRONMENT`
  environment variables. `AWS_REGION` is intentionally not declared: the
  Lambda runtime reserves and injects it.
- IAM access is scoped to the Observability log group only: the runtime role
  gets `logs:CreateLogStream` and `logs:PutLogEvents` (`grant_write`), nothing
  broader.
- Independently of OTLP export, every emitted span is written as one
  structured JSON log record (`tracing span emitted`) through the JSON log
  formatter, with the span nested under `span` and its attributes under
  `span.attributes`. The five section 15 metric filters read exactly those
  paths, so they fire whether an event arrives via OTLP ingestion or the
  structured log path. The log shape is locked by
  `tests/unit/adapters/tracing/test_span_log_shape.py`; renaming a field there
  silently breaks an alarm and must fail a test.
- The log group `/aws/lambda/finsight-{env}` carries a retention policy
  (one month; prod retains on delete), so trace data has a bounded keep time.
- Local development sends spans through the OTel collector in docker-compose
  (`observability.otlp_endpoint: http://localhost:4318/v1/traces`, set by
  #280). The collector deletes blocklisted span attributes and exports to a
  local Arize Phoenix viewer (SQLite mode, UI on 6006); dev does not point at
  Phoenix directly because that would bypass collector redaction. This
  changes only where dev spans are sent, not the port, schema or production
  path.

## Consequences

- The five section 15 alarms fire on real span data with no new alarm design.
- CloudWatch Logs ingestion is billed per GB. With content capture off in
  staging and production by default (ADR-0005), volume stays predictable.
- The OTel SDK is declared in `pyproject.toml` but not yet vendored into the
  Lambda zip; dependency vendoring remains DI-21. Until then the OTLP wiring
  is exercised by infrastructure tests, and the structured log path is the
  live alarm data source.
- CloudWatch Logs is not a trace UI: span search and inspection are limited
  compared with a dedicated trace viewer. That is acceptable while the primary
  need is alarms; if a viewer is added later, it slots in behind `TracingPort`
  and only the endpoint changes.

---

## Extension: Web BFF OTLP log forwarding (issue #396)

ADR-0015 reuses the OTLP-to-CloudWatch pattern defined here for the web BFF
running on Vercel. The web BFF forwards the eight allow-listed fields
(`request_id`, `user_id_hash`, `company_id_hash`, `role`, `endpoint`,
`status_code`, `latency_ms`, `cache_hit`) to a separate log group
`/aws/finsight/web-prod` (group name and retention from
`web.vercel.otlp_log_group` / `web.vercel.log_retention_days`, default 30
days) rather than relying on Hobby's one-hour runtime log retention.

Mechanism:

- Vercel injects the OIDC token into each function request as the
  `x-vercel-oidc-token` header. The BFF exchanges it for short-lived
  credentials via `sts:AssumeRoleWithWebIdentity` **inside** the request
  handler, then SigV4-signs the OTLP POST to
  `https://logs.{region}.amazonaws.com/v1/logs` with the
  `x-aws-log-group` / `x-aws-log-stream` routing headers.
- No long-lived AWS keys are stored in Vercel; the IAM role is scoped to
  `logs:PutLogEvents` and `logs:CreateLogStream` on `/aws/finsight/web-prod`
  only.
- Delivery is non-blocking (scheduled via Next.js `after()` so it never
  fails the request) with bounded retries (3 attempts with backoff). The
  `after()` callback returns the forwarding promise so `waitUntil` keeps the
  serverless invocation alive until STS and the POST finish.
- The OTLP endpoint does not create the target log stream, so the BFF creates
  `web-prod-bff` idempotently before the first POST in each instance.
- Repeated delivery failures are reported through a failure-marker record
  written to the same log group and surfaced by the
  `finsight-{env}-web-log-delivery-failures` CloudWatch alarm on the
  `web_log_delivery_failures` metric filter.

Retry bound (3 attempts, 200ms base backoff) and the STS session length
(900s) are fixed operational bounds, not config switches, and are not part of
`web.vercel.*`.

Owner gates: the same Vercel-OIDC role (`finsight-{env}-web-runtime`) serves log
forwarding and session storage. Its ARN is published by CDK to SSM and synced as
`WEB_SESSION_ROLE_ARN` (ADR-0015 amendment); `WEB_LOG_GROUP` comes from
`web.vercel.otlp_log_group`. No long-lived AWS keys live in Vercel.

---

## Amendment: X-Ray OTLP traces endpoint with SigV4 (issue #501)

This amendment supersedes the endpoint, header spelling and IAM bullet in the
original Decision. It does **not** change the web BFF log-forwarding extension
above, which sends OTLP **log** records to `/v1/logs` and is correct as written.

### Why the original endpoint could not deliver spans

- `OTLPSpanExporter` posts an OTLP `ExportTraceServiceRequest`.
- `https://logs.{region}.amazonaws.com/v1/logs` accepts only OTLP **log**
  payloads (`ExportLogsServiceRequest`). Signing the request would not make a
  trace payload valid there.
- The CloudWatch OTLP **traces** endpoint is
  `https://xray.{region}.amazonaws.com/v1/traces` with SigV4 service `xray`.
  X-Ray writes those spans into the `x-aws-log-group` / `x-aws-log-stream`
  named log group, and does so without requiring Transaction Search to be
  enabled first.
- The routing headers are singular (`x-aws-log-group`, `x-aws-log-stream`).
  The CDK previously emitted plural `x-aws-logs-*` names, which the endpoint
  silently ignores — that defect is fixed by this amendment.

### Decision

- `OTLP_ENDPOINT` is `https://xray.{region}.amazonaws.com/v1/traces`, with the
  region taken from the CDK stack (no hard-coded account or region, ADR-0002).
- `CloudWatchExporter` derives `(service, region)` from the endpoint host and
  SigV4-signs every request with botocore's standard credential chain. The
  signer lives in `adapters/observability/_aws_otlp_auth.py` and never reads
  environment variables; credentials can be injected for tests. Non-AWS
  endpoints (the dev collector, mock receivers) stay unsigned, so the dev
  path is unchanged.
- `OtlpEndpointExporter` (standard path) stays unsigned and generic.
- `OTLP_HEADERS` is JSON-encoded, e.g.
  `{"x-aws-log-group": "/aws/lambda/finsight-prod", "x-aws-log-stream": "finsight-prod-api"}`,
  matching the loader's `dict[str, str]` field. CDK previously emitted
  comma-separated `key=value` pairs, which the loader could not validate.
- IAM: the runtime role keeps `grant_write` on the Observability log group and
  additionally gets `xray:PutTraceSegments` (the endpoint writes spans with
  the caller's identity).
- `ObservabilityStack` adds an X-Ray resource policy so CloudWatch Logs can
  index a sample of the log group's spans as trace summaries
  (`xray:PutSpansForIndexing`, `xray:GetIndexingRules`) without requiring
  Transaction Search. That is the path X-Ray documents for viewing traces from
  a custom log group; the account-level indexing percentage (1% by default and
  free) stays an operational setting, not part of this stack.

### ADOT / X-Ray evaluation

- **ADOT Lambda layer** — bundles the collector and the X-Ray exporter and
  gives automatic upstream instrumentation, but adds roughly 50 MB to every
  function's deployment package and about 100 ms of cold-start overhead, plus
  another config surface to keep in sync with the app's exporter. Rejected:
  the in-process OTLP exporter already emits the spans and SigV4 signing is a
  small adapter, so the layer buys nothing for this workload.
- **X-Ray SDK / daemon (`PutTraceSegments`)** — requires segment/subsegment
  marshalling and has no OTLP story. Rejected.
- **X-Ray OTLP endpoint (chosen)** — one OTLP path for both dev and AWS: in
  dev the collector receives unsigned OTLP; in AWS the same exporter signs and
  sends to X-Ray. X-Ray supplies the trace waterfall / transaction search UI,
  while the custom log group retains the span records for metric filters and
  bounded inspection.

### Consequences

- Spans land in `/aws/lambda/finsight-{env}` through X-Ray and are visible in
  the X-Ray trace waterfall, satisfying both the log-group and trace-viewer
  requirements. At the default 1% indexing rate only a sample of traces is
  searchable in X-Ray; raise the account-level indexing rule if full trace
  search is needed (paid above the free 1%).
- X-Ray becomes a runtime dependency: the execution role must call
  `xray:PutTraceSegments`, and X-Ray ingestion pricing applies alongside
  CloudWatch Logs ingestion.
- Missing AWS credentials now fail the export loudly (a `ValueError` from the
  signer) instead of silently posting an unsigned request that the endpoint
  rejects.
