# Vercel Rollback Runbook (issue #396)

Operational runbook for the Vercel production cutover. Linked from
`docs/plans/phase2/phase2_spec.md` section 9 (Vercel deployment).

## Vercel promotion rollback

Vercel keeps prior deployments; instant rollback promotes the previous
deployment to production without rebuilding.

1. Open the Vercel dashboard -> project -> Deployments.
2. Find the last known-good production deployment.
3. Click "..." -> "Promote to Production".
4. Verify https://finsight.sahcreatives.com serves the previous build.

Note: promotion does **not** revert environment variables. If the bad release
depended on changed env vars, also run the SSM re-sync below.

## Bad sync rollback (re-sync from last-known-good SSM values)

If a sync wrote bad values, roll back by re-running the sync script against
last-known-good SSM values:

1. Restore the previous values in SSM under `/finsight/prod/web/` (the
   allow-listed keys: `BACKEND_API_URL`, `COGNITO_REGION`,
   `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`, `AWS_REGION`, `SESSION_STORE`,
   `SESSION_TABLE_NAME`, `SESSION_COOKIE_SECURE`, `WEB_SESSION_ROLE_ARN`,
   `WEB_LOG_GROUP`). `WEB_SESSION_ROLE_ARN` and `WEB_LOG_GROUP` are written by
   the `WebLoggingStack`; restore them by redeploying that stack rather than
   hand-editing the parameters.
2. Run `uv run python scripts/sync_vercel_env.py --environment prod --region "$AWS_REGION"`.
3. Confirm `sync_vercel_env.py --check-preview-scope` passes.
4. Trigger the Vercel Deploy Hook (or promote the previous deployment) to
   redeploy with the restored values.

The sync script snapshots and compensates on failure; a failed re-sync
restores its own preflight snapshot and blocks the redeploy.

## Deploy Hook secret

- The Deploy Hook URL is stored as the GitHub secret `VERCEL_DEPLOY_HOOK_URL`.
- Treat it as a secret URL: never log it, never print the response body.
- Rotation: revoke the hook in the Vercel dashboard and update the GitHub
  secret; re-run the production workflow.

## OIDC trust (web runtime identity)

The BFF has no long-lived AWS keys. It assumes one scoped role via Vercel OIDC
(`x-vercel-oidc-token`) for both log forwarding and DynamoDB session reads and
writes. Setup:

1. Apply the CDK `WebLoggingStack` (prod). It creates
   `/aws/finsight/web-prod` (retention from `web.vercel.log_retention_days`,
   default 30), the `finsight-prod-web-runtime` role, and the SSM parameter
   `/finsight/prod/web/WEB_SESSION_ROLE_ARN`.
2. The role trusts the Vercel **team issuer** `https://oidc.vercel.com/fin-sight10`
   with audience `https://vercel.com/fin-sight10` and subject
   `owner:fin-sight10:project:finsight-ai:environment:production`
   (`infra/cdk/config/envs.yaml` -> `web_logging`). A mismatch makes STS reject
   every exchange.
3. Permissions: `logs:CreateLogStream`/`logs:PutLogEvents` on the web log group
   only, and `dynamodb:GetItem`/`PutItem`/`DeleteItem` on
   `finsight-prod-sessions` only.
4. The role ARN reaches Vercel through the normal SSM -> Vercel sync as
   `WEB_SESSION_ROLE_ARN`; do not set it by hand.

The deploy workflow only deploys `WebLoggingStack` for prod. Symptom of a broken
trust: sign-in returns `503 temporarily_unavailable` (the session write cannot
be signed) and no records land in `/aws/finsight/web-prod`. Check CloudTrail
`AssumeRoleWithWebIdentity` events and the Vercel runtime logs.

## Pro upgrade triggers

Hobby is an interim choice. Upgrade to Pro (runbook decision, not a config
switch) when any of the following is needed:

- Commercial use
- More than 10 concurrent function executions
- Functions longer than 300 seconds
- Log Drains (long-term retention beyond the OTLP path)
- Usage API access
- Password-protected previews

## Owner gates

- Custom-domain CNAME correction: `finsight.sahcreatives.com` must resolve to
  the Vercel deployment; until corrected the raw `execute-api` URL is used for
  `BACKEND_API_URL`.
- Pending LLM provider keys in SSM: until they land, `/ask` returns the
  graceful `insufficient_data` envelope.
