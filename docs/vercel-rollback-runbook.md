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

1. Restore the previous values in SSM under `/finsight/prod/web/` (the eight
   allow-listed keys: `BACKEND_API_URL`, `COGNITO_REGION`,
   `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`, `AWS_REGION`, `SESSION_STORE`,
   `SESSION_TABLE_NAME`, `SESSION_COOKIE_SECURE`).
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

## OIDC trust (web log forwarding)

The web BFF assumes the scoped role via Vercel OIDC (`x-vercel-oidc-token`
header). Setup once:

1. Apply the CDK `WebLoggingStack` (prod) to create
   `/aws/finsight/web-prod` (retention from `web.vercel.log_retention_days`,
   default 30) and the `finsight-web-log-forwarder` role with trust on
   `https://oidc.vercel.com`.
2. Copy the role ARN from the CDK output into the Vercel project env var
   `WEB_LOG_ROLE_ARN` (production scope only).
3. Copy the log group name into `WEB_LOG_GROUP` (production scope only).
4. Verify the trust policy subject matches the production deployment
   (`owner:<team>:project:<project>:environment:production`).

If the trust is broken, no records land in `/aws/finsight/web-prod` and the
`finsight-prod-web-log-delivery-failures` alarm stays silent — check
CloudTrail `AssumeRoleWithWebIdentity` events and Vercel runtime logs.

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
