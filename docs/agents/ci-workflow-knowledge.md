# CI Workflow Knowledge Base

> **Purpose:** Document all known CI failures, their root causes, and fixes so future agents only work on NEW bugs.

---

## Workflows Overview

| Workflow | Trigger | Key Jobs |
|----------|---------|----------|
| **CI Pipeline** (`.github/workflows/ci.yml`) | PR, push to main | Lint, Typecheck, Unit/Contract/Switch/Integration/Security Tests, Migrations, Golden Set Gate, Dependency Audit/Review, Infra Synth, Build Check, Coverage |
| **Web** (`.github/workflows/web.yml`) | PR, push to main | Typecheck, Lint, Test, Build, API drift check, Preview build + smoke + a11y |
| **Advanced Quality Gates** | PR, push to main | Bandit SAST, pip-audit, Trivy |
| **Security Scan** | PR, push to main | Bandit SAST, pip-audit, Trivy |
| **OpenAPI Contract** | PR, push to main | OpenAPI contract validation |
| **Vercel Preview Guard** | PR | Assert no production value is preview-scoped |

---

## Known Failures & Fixes (DO NOT RE-FIX THESE)

### 1. Accessibility: `label-content-name-mismatch` on Search Buttons

**Symptom:** Web workflow "Preview mock build, smoke, and a11y checks" fails with:
```
serious: label-content-name-mismatch — Elements must have their visible text as part of their accessible name [.h-9]
```

**Root Cause:** Search button in sidebar/mobile drawer had visible text "Search\nCtrl K" (newline) but `aria-label="Search Ctrl K"` (space). axe requires visible text to be contiguous subsequence of accessible name.

**Fix Applied (commit b7d4c47):**
- `web/src/components/shell/sidebar.tsx`: Added explicit space between "Search" and command key
- `web/src/components/shell/mobile-drawer.tsx`: Same fix

**Verification:** Run `npm run test:a11y` locally in `web/` dir.

---

### 2. Dependency Review: `python-jose` GHSA-3qf3-8w2g-rqmx

**Symptom:** CI Pipeline "Dependency Review" job fails:
```
uv.lock » python-jose@3.5.0 – python-jose algorithm confusion guard bypassed by DER-encoded public keys (critical severity)
```

**Root Cause:** `python-jose@3.5.0` has CVE for algorithm confusion bypass. No fixed version on PyPI (3.5.0 is latest).

**Fix Applied (commit b7d4c47, 21f3f53):**
- Added `allow-ghsas: GHSA-3qf3-8w2g-rqmx` to `.github/workflows/ci.yml` dependency-review step
- Track upstream: https://github.com/mpdavis/python-jose/issues/603

---

### 3. Dependency Review: `ecdsa` GHSA-wj6h-64fc-37mp

**Symptom:** CI Pipeline "Dependency Review" job fails (after python-jose fix):
```
uv.lock » ecdsa@0.19.2 – Minerva timing attack on P-256 in python-ecdsa (high severity)
```

**Root Cause:** `ecdsa@0.19.2` has Minerva timing attack vulnerability. No fixed version on PyPI.

**Fix Applied (commit 21f3f53):**
- Added `GHSA-wj6h-64fc-37mp` to `allow-ghsas` list in `.github/workflows/ci.yml`
- Track upstream: https://github.com/tlsfuzzer/python-ecdsa/issues/183

---

### 4. Web Build: Preview API Target Mock

**Symptom:** Web workflow "Build the preview with the mock BFF" fails if env vars missing.

**Required Env Vars for Preview Build:**
```bash
NODE_ENV=production
VERCEL_ENV=preview
PREVIEW_API_TARGET=mock
SESSION_STORE=memory
SESSION_COOKIE_SECURE=true
```

**Smoke Test Endpoints:**
- `GET /api/backend/health` → `{"mode":"mock"}`
- `GET /api/backend/current-user` → contains "Preview Company"
- `GET /api/backend/kpis` → contains `"contract_version":1`

---

### 5. Deploy: Smoke Gate 500 — `email-validator is not installed`

**Symptom:** `Deploy` "Smoke Tests (Deploy Gate)" fails with
`GET /health` → 500. CloudWatch `/aws/lambda/finsight-prod-api` shows:
```
Runtime.ImportModuleError: Unable to import module 'finsight.entrypoints.api.main':
email-validator is not installed, run `pip install 'pydantic[email]'`
```

**Root Cause:** The Lambda packaging trim list assumed too many packages were
provided by the managed Python 3.12 runtime. Verified against
`public.ecr.aws/lambda/python:3.12`: only **boto3, botocore, s3transfer,
jmespath, python-dateutil, six, urllib3 and pip** are pre-installed.
`certifi`, `charset-normalizer`, `idna`, `requests`, `setuptools`, `wheel` and
`packaging` are **not** — and `email_validator.syntax` imports `idna` at module
load, which pydantic reports as "email-validator is not installed".

**Fix Applied:** `scripts/build_lambda.py` now defines `LAMBDA_RUNTIME_DEPS`
with the verified list and only unions those into `SHARED_TRIMMED_DEPS`.
`tests/unit/scripts/test_build_lambda.py` pins the verified set and asserts the
vendored packages (idna, requests chain) reach `api.zip`.

**Verification:** `uv run pytest tests/unit/scripts/test_build_lambda.py -q`
plus an import check inside the runtime image:
`docker run --rm -v <unzipped-api>:/var/task public.ecr.aws/lambda/python:3.12 python -c "import finsight.entrypoints.api.main"`.

---

### 6. Deploy: Smoke Gate 401 — smoke job sent a Cognito **ID** token

**Symptom:** `Deploy` "Smoke Tests (Deploy Gate)" fails with
`GET /health` → 401 `{"detail":"Authentication failed."}` while an unauthenticated
`curl https://<domain>/health` returns 200. CloudWatch shows no Lambda error.

**Root Cause:** `AuthMiddleware` verifies Cognito **access** tokens
(`token_use="access"`); the deploy workflow's `admin-initiate-auth` step
requested `AuthenticationResult.IdToken`. The verifier also relied on `aud`
for client binding, but Cognito access tokens carry `client_id` and no `aud`.

**Fix Applied:** `.github/workflows/deploy.yml` requests
`AuthenticationResult.AccessToken`; `jwt_verifier` rejects tokens whose
`client_id` does not match the configured app client.
`tests/unit/scripts/test_smoke_test.py` pins the workflow token type and
`tests/unit/core/security/test_jwt_verifier.py` covers the real access-token
claim shape (no `aud`), ID-token rejection and cross-client rejection.

---

## Pre-Flight Checklist (Run Before Pushing)

```bash
# From repo root
make preflight

# Or individually:
# Python side
uv run pytest tests/ -x -q
uv run python scripts/check_local_bootstrap_parity.py

# Web side (from web/)
npm run typecheck
npm run lint
npm run test
npm run test:a11y
npm run build
```

---

## Debugging CI Failures

### View Failed Job Logs
```bash
gh run list --branch <branch-name> --limit 5
gh run view <run-id> --log-failed
gh run view <run-id> --job <job-id> --log
```

### Common Patterns

| Error Pattern | Likely Cause | Check |
|---------------|--------------|-------|
| `label-content-name-mismatch` | a11y visible text vs aria-label mismatch | Search button text spacing |
| `Dependency review detected vulnerable packages` | New CVE in uv.lock or package-lock.json | Check `allow-ghsas` in ci.yml |
| `Preview mock smoke checks failed` | Mock BFF not returning expected values | Check `/api/backend/health`, `/current-user`, `/kpis` |
| `axe must report zero serious or critical violations` | New a11y violation on screen | Run `npm run test:a11y` locally |

---

## Adding New Allow-GHSAs

When a new vulnerability appears in Dependency Review:

1. **Verify no fixed version exists:** Check PyPI/npm for patched version
2. **Check severity:** Only allow `high`/`critical` if no fix available
3. **Document upstream tracking:** Add comment with GitHub issue URL
4. **Update ci.yml:** Add to `allow-ghsas` comma-separated list
5. **Commit with clear message:** `ci: add <package> GHSA-XXXX to allow-ghsas`

Example:
```yaml
allow-ghsas: GHSA-3qf3-8w2g-rqmx,GHSA-wj6h-64fc-37mp,GHSA-NEW-ID
```

---

## Architecture Invariant Tests

Located in `tests/architecture/`. Key invariants:
- Module naming: snake_case of class name
- One public class per file
- No `os.getenv`/`os.environ` in domain/application/adapters/entrypoints/composition
- Config through `_resolve_config`/constructor injection only

Run: `pytest tests/architecture -q`

---

## Golden Set Gate

Located in `tests/golden_set/`. Runs pilot + standard configs.

Run: `uv run pytest tests/golden_set/ -v`

---

## When to Escalate

**Stop and escalate if:**
- A fixed vulnerability reappears (should have been upgraded)
- New failure doesn't match any documented pattern
- Multiple unrelated tests fail simultaneously (infrastructure issue)
- `make preflight` fails locally but passes on CI (or vice versa)

---

## Quick Reference: All Fixed GHSA IDs

| GHSA ID | Package | Severity | Fixed in Commit | Upstream Tracking |
|---------|---------|----------|-----------------|-------------------|
| GHSA-3qf3-8w2g-rqmx | python-jose@3.5.0 | Critical | b7d4c47 | mpdavis/python-jose#603 |
| GHSA-wj6h-64fc-37mp | ecdsa@0.19.2 | High | 21f3f53 | tlsfuzzer/python-ecdsa#183 |

---

*Last updated: 2026-12-02*
*Commits: b7d4c47, 21f3f53*
