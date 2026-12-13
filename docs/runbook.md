# Runbook

**Status: verified (Stage D-8).** These procedures are exercised by the Deploy
workflow (`.github/workflows/deploy.yml`) which runs on every push to `main`,
and the Lambda alias rollback path was exercised once against the live
production function. See [deployment.md](deployment.md) for the deployment
pipeline and the owner-gated steps.

## Overview

Operational procedures for FinSight AI in production/staging environments.

## Deployment
See [Deployment Guide](deployment.md).

## Rollback Procedures

### Lambda Functions (alias-based, verified 2026-11-18)

The deploy workflow publishes a new Lambda version on every deploy and keeps
the `live` alias on the last known-good version until the smoke gate passes.

1. List published versions:
   ```bash
   aws lambda list-versions-by-function --function-name finsight-prod-api --region us-east-1
   ```
2. Shift the `live` alias to the previous version:
   ```bash
   aws lambda update-alias --function-name finsight-prod-api --name live \
     --function-version <previous-version> --region us-east-1
   ```
3. Verify the previous version still serves through the alias:
   ```bash
   aws lambda invoke --function-name arn:aws:lambda:us-east-1:069632763967:function:finsight-prod-api:live \
     --cli-binary-format raw-in-base64-out --payload '{"version":"2.0","routeKey":"GET /health","rawPath":"/health","requestContext":{"http":{"method":"GET","path":"/health"}}}' /tmp/health.json
   cat /tmp/health.json   # expect {"status":"ok"}
   ```
4. Re-run the smoke tests against the endpoint once the alias is stable.
5. To move forward again, publish a new version and point the alias at it (or
   re-run the deploy workflow).

The endpoint (`GET /health`) is also reachable directly through API Gateway,
which invokes `$LATEST`; the alias is the rollback lever and is exercised
independently of the gateway integration.

### Database Migrations
**Critical**: Do not use `alembic downgrade` in production.
- Schema changes are forward-only. A broken migration is fixed by a new
  forward migration, never by `alembic downgrade`.
- For catastrophic data loss/corruption, restore the Neon database from a
  point-in-time backup (Neon console → Branches → Restore). Document the
  restore point and re-run `alembic upgrade head` only after the restore.
- `alembic downgrade` is forbidden in production; CI and runbooks must not
  invoke it.

### Database Migrations
**Critical**: Do not use `alembic downgrade` in production.
1. If migration causes issues, write a forward fix migration
2. For catastrophic issues, restore from backup
3. Document restore procedure and test in staging regularly

### Container Deployments
1. Redeploy previous image by digest
2. Verify container health
3. Check logs

## Monitoring
- CloudWatch Logs: `/aws/lambda/finsight-{env}-api` and
  `/aws/lambda/finsight-{env}-gateway` (gateway writes NDJSON litellm chunks)
- CloudWatch Dashboards/Alarms (via ObservabilityStack)
- Structured OTLP spans exported to the X-Ray OTLP traces endpoint
  (`https://xray.{region}.amazonaws.com/v1/traces`, SigV4 service `xray`),
  routed into `/aws/lambda/finsight-{env}` by the `x-aws-log-group` /
  `x-aws-log-stream` headers in the `OTLP_HEADERS` env var wired by the
  Compute stack. Spans also appear in X-Ray (issue #501).

## Incidents
1. Assess impact
2. Rollback if necessary
3. Document in incident report
4. Follow up with post-mortem

## Environment surgery

The API function's environment is CDK-managed plus secret-backed values:

- CDK-managed (buckets, tables, queues, Cognito ids, gateway URL): changed
  only by CDK deploys — never edit these by hand.
- Secret-backed (`VECTOR_DB_*`, `MODEL_GATEWAY_AUTH_TOKEN`): re-injected by
  `scripts/sync_lambda_env.py` after every deploy. If a deploy lands without
  them, run it manually:

  ```bash
  uv run python scripts/sync_lambda_env.py --environment prod --region us-east-1
  ```

  The script fails loudly if the Neon URL is missing, if the master key
  still holds a scaffold placeholder, or if the source-viewer signing key
  is missing. It prints no secret values.

## Secrets Management
- SSM Parameter Store (`/finsight/<env>/...` SecureStrings) for the Neon DSN
  and the model-gateway master key; rotate with
  `aws ssm put-parameter --overwrite`
- `MODEL_GATEWAY_AUTH_TOKEN` on the API Lambda must be re-synced after every
  master-key rotation
- Never commit secrets; never route secrets through CDK synthesis
- Use GitHub OIDC for CI/CD

## Identity Link Backfill

Repair missing or email-shaped user identity links by reading the authoritative
Cognito subject (`sub`) for each affected Company Admin.

```bash
# Dry run (default): report planned changes without writing
uv run python -m finsight.platform.main backfill-identity-links --company <company-id>

# Apply changes
uv run python -m finsight.platform.main backfill-identity-links --company <company-id> --apply

# All companies (omit --company)
uv run python -m finsight.platform.main backfill-identity-links --apply
```

### When to run
- A Company Admin cannot sign in on first attempt and shows
  "temporarily unavailable".
- The current-user bootstrap resolves the caller's Company and Role from the
  verified Cognito subject. If the local user's `identity_id` is `NULL` or
  email-shaped (e.g. `admin@example.com`), the lookup fails.

### What it does
1. Scans users whose `identity_id` is missing or email-shaped (contains `@`).
2. For each user, looks up the Cognito `sub` attribute by email (the pool uses
   email as the username).
3. In dry-run mode, prints a table of planned repairs.
4. In `--apply` mode, writes the subject only when the current link is missing
   or email-shaped. A correct subject-shaped link is never overwritten.
5. Exits non-zero if any lookup or write fails.

### Idempotency and safety
- Dry run is the default; no data is written without `--apply`.
- A second `--apply` is a no-op: already-correct links are skipped.
- Scope can be limited to one Company with `--company <id>`.
- Fails loudly on Cognito or database errors; partial runs are visible.
