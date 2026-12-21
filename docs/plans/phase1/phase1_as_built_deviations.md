# Phase 1 As-Built Deviations Addendum

**Status:** As-built truth for Phase 1, verified against the repository on 2026-11-21.
**Tickets:** #350 (this addendum), child of #345 (Phase 2 spec).
**Parent plans (authoritative for scope and architecture):** `docs/plans/project_requirement/finsightAI.md`, `docs/plans/architecture/phase1/finsight_mvp_hld.svg`, `docs/plans/phase1/phase1_mvp_plan.md`, and the binding `docs/plans/project_requirement/finsight_config_switches.md` and `docs/plans/aws-infra-cicd-plan.md`.

## 1. Purpose and precedence

The parent plans remain authoritative for **scope and architecture**, and the binding Mandatory Policies in `AGENTS.md` still govern all implementation work. They are not edited by this addendum. This addendum records where the **implemented Phase 1 system actually differs** from those plans; it is the source of truth for what the current baseline is. It does not license disregarding a binding rule: if a parent plan, the Config Switch Guide, an ADR, a UI standard and the code disagree, **stop and escalate** before changing behaviour, as `AGENTS.md` requires. Do not silently "fix" the code back to older plan text, and do not treat a documented deviation as permission to breach a binding policy.

Every entry below is backed by a file:line citation. Where a plan statement and the as-built code conflict, both are shown. Deployment claims are about what the repository's workflow, CDK config and deployment records show, not an independent AWS console audit.

Related records: ADR-0002 (IaC), ADR-0004 (document lifecycle), ADR-0005 (LLM content capture), ADR-0006 (OTLP to CloudWatch), ADR-0007 (span schema), `docs/plans/phase1/phase1_reconciliation.md`, `docs/deployment.md`, `docs/runbook.md`.

---

## 2. Document lifecycle and the upload form (`upload_types`)

**Deviation:** `upload_types` is only `new` / `update`. There is no `delete` control in the upload form; delete, restore and permanent purge are document-library actions.

- Accepted ADR-0004 removes `delete` from upload and moves delete/restore/purge to the document library and recycle bin: `docs/adr/0004-document-lifecycle-separation.md:24-38`, `:42-50`.
- The Phase 1 plan already reflects this: `docs/plans/phase1/phase1_mvp_plan.md:144`, `:156`, `:180`, `:223`. The HLD upload form likewise lists "Category, upload type (New, Update), draft or final": `docs/plans/architecture/phase1/finsight_mvp_hld.svg:79`.
- Binding config rule: `upload_types` must be exactly `new` and `update` — `docs/plans/project_requirement/finsight_config_switches.md:115`, `:291`. As-built config matches: `config/schema.yaml:299`, `config/test.yaml:233`.
- API constant and rejection of any other value: `src/finsight/entrypoints/api/upload.py:82`, `:599-605`.
- UI allows only the configured types (falling back to `new`/`update`), shows category, period, status, replacement target and file picker, and renders no delete control: `web/src/app/(app)/upload/upload-form.tsx:157-161`, `:574-588`, `:591-671`. The user-supplied prototype agrees: `prototype/upload.html:63-67`.
- Lifecycle is implemented through the document library: `web/src/app/(app)/documents/documents-library.tsx:437-484`, `:926-960`; the API uses an action-based dispatcher rather than separate REST verbs: `src/finsight/entrypoints/api/documents.py:283-297`, `:770-777`.

**Do not phrase this as "document management is create/read only".** Delete, restore and purge exist and work; they are just not upload actions.

**Stale source to ignore:** `UI_STANDARDS.md:716` still says "Keep API `upload_type: delete`". That contradicts ADR-0004, the Phase 1 plan, the binding config rule and the as-built API. (`UI_STANDARDS.md` is currently modified in the working tree; it is not edited by this addendum.) The Config Switch Guide is internally inconsistent too: its §5.25 bullet still lists `new`, `update` **or** `delete` as upload types (`docs/plans/project_requirement/finsight_config_switches.md:742`), while its §3 and §4 rules do not (`:115`, `:291`). Follow §3/§4 and the code.

---

## 3. Pilot database is Neon, not Aurora

**Deviation:** the pilot runs on **Neon Postgres with pgvector**. Aurora Serverless v2 + pgvector remains the standard path in code and CDK but is **undeployed in the pilot**.

- The Phase 1 plan and Config Switch Guide specify Aurora: `docs/plans/phase1/phase1_mvp_plan.md:35-36`, `:126`, `:169`, `:275`; `docs/plans/project_requirement/finsight_config_switches.md:225-232`. The later AWS infra plan deliberately changed the pilot to Neon: `docs/plans/aws-infra-cicd-plan.md:17`, `:38-39`, `:56`.
- As-built switch `switches.vector_store` defaults to `neon_pgvector` (`config/schema.yaml:21`, `src/finsight/core/config/models/switches_config.py:14-15`); dev, test and prod use Neon (`config/dev.yaml:12`, `config/test.yaml:11`, `config/prod.yaml:12`). Staging is configured for `aurora_pgvector` (`config/staging.yaml:11`) but staging is not a deployed environment (`docs/plans/aws-infra-cicd-plan.md:6`, `:15`).
- Both adapters are implemented and selected by composition: `src/finsight/composition/container.py:1674-1705`; both paths are tested in `tests/unit/switches/test_vector_store_switch.py:17-27`.
- Prod has no VPC, NAT gateway or Lambda `VpcConfig`: `infra/cdk/app/app.py:74-89`, `infra/cdk/stacks/env_config.py:76-81`, asserted in `infra/cdk/tests/test_pilot_network_synth.py:94-126`. Aurora is only created when the standard path is selected: `infra/cdk/stacks/data.py:321-346`.
- **Implementation is provisioned Aurora, not Serverless v2**, on the standard path: `infra/cdk/stacks/data.py:328-342`. Do not describe the Aurora path as Serverless v2.
- Migration and restore are Neon-based: `scripts/run_migration.py:1-16`, `:32-45`, `:126-150`; `docs/runbook.md:46-54`. The Neon connection string is held in SSM at `/finsight/prod/neon/database_url` (`docs/deployment.md:136-147`). Neon free-plan limits therefore apply (`docs/plans/aws-infra-cicd-plan.md:48`).
- Consequence for Phase 2: do not assume an Aurora cluster, VPC or KMS customer key exists in the pilot. Any new KPI store or chart data path must work against Neon on the pilot path.

---

## 4. The three infra switches (as-built names differ from the plan)

The AWS infra plan names these `vector_store`, `secrets.provider` and `observability.backend` (`docs/plans/aws-infra-cicd-plan.md:17-19`, `:54-58`). The implementation puts all three under the flat `switches:` namespace with different names for two of them.

| Concern | Plan name | **As-built key** | Pilot value | Standard path | Evidence |
| --- | --- | --- | --- | --- | --- |
| Vector/database backend | `vector_store` | `switches.vector_store` | `neon_pgvector` | `aurora_pgvector` | `config/schema.yaml:21`; `src/finsight/core/config/models/switches_config.py:14-15`; selection `src/finsight/composition/container.py:1674-1705` |
| Secrets backend | `secrets.provider` | `switches.secrets_provider` | `parameter_store` | `secrets_manager` | `config/schema.yaml:22`; `src/finsight/core/config/models/switches_config.py:16-17`; selection `src/finsight/composition/container.py:1752-1784`; adapters `src/finsight/adapters/secrets/` |
| Observability/log backend | `observability.backend` | `switches.observability_backend` | `cloudwatch` | `otlp_endpoint` | `src/finsight/core/config/models/switches_config.py:18-19`; consumed in `src/finsight/adapters/tracing/_tracing_config.py:58-71`, `:127-154` |

Additional as-built details:

- `switches.observability_backend` is **not written in any config YAML**; the typed default `cloudwatch` applies. Backend-specific endpoints live under `observability.*` (`src/finsight/core/config/models/observability_config.py:15-23`, `:31-45`). The comment in the model still calls `cloudwatch` the pilot and `otlp_endpoint` the standard path (`src/finsight/core/config/models/switches_config.py:18-19`).
- `switches.secrets_provider` is set only in `config/schema.yaml:22`; no environment YAML overrides it. SSM Parameter Store is the source of truth for secret **values**: `scripts/sync_lambda_env.py:2-24`, `:52-67`; `docs/deployment.md:134-151`. `config/schema.yaml:2` calls itself the source of truth for configuration — read that as non-secret configuration values only.
- Both paths of all three switches are tested and unknown values fail loudly: `tests/unit/switches/test_vector_store_switch.py:17-27`, `tests/unit/switches/test_secrets_provider_switch.py:17-30`, `tests/unit/switches/test_observability_backend_switch.py:27-110`; coverage map `tests/unit/switches/test_switch_coverage.py:20-39`. <!-- pragma: allowlist secret -->
- Only four active switch values are logged at startup (secrets provider, vector store, observability backend, LLM transport) — `src/finsight/core/config/loader.py:191-205` — not all switch values as the Config Switch Guide requires (`docs/plans/project_requirement/finsight_config_switches.md:47`).
- **Extra switch not in either plan's three-switch table:** `switches.llm_transport` with `remote_gateway` / `in_process` (`src/finsight/core/config/models/switches_config.py:20-21`). Prod uses `remote_gateway` (`config/prod.yaml:16-18`, `infra/cdk/config/envs.yaml:64`); dev/staging and the schema default use `in_process` (`config/schema.yaml:26-27`, `infra/cdk/config/envs.yaml:10`, `:39`). Prod therefore builds separate `api.zip` and `gateway.zip` artifacts (`scripts/build_lambda.py:1-20`).

---

## 5. Config values that differ from the Config Switch Guide pilot/standard table

The guide's §3 pilot block (`docs/plans/project_requirement/finsight_config_switches.md:70-238`) uses placeholder providers and several thresholds that were never adopted. Effective config is `config/schema.yaml` deep-merged with `config/<env>.yaml` and validated into typed models (`src/finsight/core/config/loader.py:29-36`, `:128-143`, `:174-189`; `src/finsight/core/config/models/config.py:44-76`).

| Setting | Guide pilot | **As built** | Evidence / note |
| --- | --- | --- | --- |
| `models.answer.primary` | `provider_a/model_strong` (`:138`) | `groq/openai/gpt-oss-120b` | `config/schema.yaml:36` |
| `models.answer.primary_fallbacks` | `provider_b/model_strong`, `provider_c/model_strong` (`:140-141`) | `gemini/gemini-3.6-flash`, `nvidia_nim/google/gemma-4-31b-it` | `config/schema.yaml:38-39`; fallback 3 `self_hosted/open_model_small` still matches (`:40`) |
| `models.answer.cheap` | `provider_a/model_small` (`:143`) | `groq/openai/gpt-oss-20b` | `config/schema.yaml:41`; cheap fallback 2 reuses the primary model (`:44` vs `:36`) |
| `models.embedding.primary` | `provider_a/embed_model` (`:155`) | `gemini/gemini-embedding-001` | `config/schema.yaml:53` |
| `models.rerank.primary` | `self_hosted/cross_encoder_small` (`:161`) | `cohere/rerank-english-v3.0` | `config/schema.yaml:59`. **This also conflicts with D9** ("NVIDIA NIM is the fallback and the reranker", `docs/plans/phase1/phase1_mvp_plan.md:43`, `:206`) — the as-built reranker provider is Cohere. |
| `models.answer.*_fallbacks[3]` (final safety net) | `self_hosted/open_model_small`, "self-hosted, in-region, open-source… must not depend on an outside provider" (`:142`, `:147`, `:255`, `:402`) | Same config string, but **aliased at the adapter level** to `bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0` | No self-hosted server exists in this deployment; litellm rejects the placeholder with "LLM Provider NOT provided" (prod gateway logs, Dec 2026), so the safety net never worked. `src/finsight/adapters/llm/_self_hosted_alias.py`; regression: `tests/unit/core/config/test_prod_bedrock_model_lifecycle.py`. The alias target is active, approved, priced, and distinct within the primary chain; the cheap chain aliases to its own fallback 1 because no fourth approved active chat model exists. The earlier candidate `bedrock/anthropic.claude-3-5-haiku-20241022-v1:0` is retired by AWS (prod call: "end of its life", Dec 2026) and was removed from the approved/price catalogs. The alias target is AWS-managed but **not** literally self-hosted, so the guide's "no outside provider" intent remains unmet as built; a true safety net would require standing up a self-hosted inference endpoint. |
| `retrieval.rerank_top_n` | `50` (`:179`) | `20` | `config/schema.yaml:311`, also runtime `reranker.top_n: 20` at `:182` |
| Cache TTL | `cache.ttl_seconds: 3600` (`:192`) | `caches.answer_cache.ttl_seconds: 86400` | `config/schema.yaml:193`; the guide-named key exists only as an unused typed default in `src/finsight/core/config/models/cache_config.py:9` |
| Role cache TTL | `auth.role_cache_seconds: 60` (`:196`) | `caches.role_cache.ttl_seconds: 3600`; key `auth.role_cache_seconds` does not exist | `config/schema.yaml:198`; `src/finsight/core/config/models/role_cache_config.py:11` |
| `auth.refresh_token_days` | `7` (`:197`) | key absent from all config and typed models | `docs/plans/project_requirement/finsight_config_switches.md:197`; `src/finsight/core/config/models/config.py:44-76` |
| Job retry count | `consistency.job_max_receive_count: 5` (`:214`) | effective `3` via `queue.max_receive_count` | `config/schema.yaml:215`; `src/finsight/core/config/models/queue_config.py:17`, `:32-36`. The guide-named field is an unused default (`src/finsight/core/config/models/consistency_config.py:11`). |
| Chunking | "Semantic chunking is not used" (`:711`) | `readers.chunking.strategy: semantic` **and** `ingestion.chunk_strategy: structure_recursive` | `config/schema.yaml:171`, `:286`; both exist as built |
| `environment` | `environment: prod` (`:73`) | `app.environment`: `development`/`test`/`staging`/`production` | `config/schema.yaml:11`, `config/prod.yaml:5`, `src/finsight/core/config/models/environment.py:4-8` |
| `scale.*`, `database.*`, `traffic.*`, `protection.*`, `lambda.*`, `cache.*`, `edge.*` | pilot values in §3 | **No YAML section**; values come from Pydantic defaults only, so a literal `lambda:` block would even be rejected (the typed field is `lambda_`) | `src/finsight/core/config/models/config.py:68-76`, `src/finsight/core/config/models/strict_base_model.py:9-16` |

Also as built and absent from the guide: `models.approved_models` and `models.region` (`config/schema.yaml:34`, `:69-99`), the whole `llm:`, `vector_store:`, `readers:`, `reranker:`, `caches:`, `queue:`, `storage:`, `security:` and `observability:` connection/runtime sections (`config/schema.yaml:105-265`), and `config/test.yaml` (not in the guide's file layout at `:56-64`). The model IDs and rate limits in config follow D9's provider choices rather than the guide's placeholders (`docs/plans/phase1/phase1_mvp_plan.md:43`).

**Standard rollback profile does not exist as a config file.** No `config/*standard*` file sets the guide's standard values (`waf_enabled: true`, `key_mode: kms_customer`, `scan_reader: textract`, `table_reader: textract`, `snapstart_enabled: true`, `rds_proxy_enabled: true`, `standby_reader_enabled: true`, `question_provisioned_concurrency: 2`; guide line 236). Current pilot values remain: `key_mode: aws_managed` in all env files (`config/dev.yaml:122`, `config/test.yaml:273`, `config/staging.yaml:83`, `config/prod.yaml:117`), free readers `tesseract`/`pdfplumber` (`config/schema.yaml:295-296`), WAF off (`infra/cdk/config/envs.yaml:31`, `:56`, `:84`). Note that `docs/plans/phase1/phase1_reconciliation.md:202-217` presents these as pilot values matching the Guide, with standard values only as documented rollback targets — it does not point to a standard config profile, and none exists. Its `min_capacity_acu: 0.5 (staging/prod)` row is also unsupported by any YAML `database:` section.

**Validation rules are only partially enforced.** `docs/plans/phase1/phase1_reconciliation.md:139` claims all 64 §4 rules are enforced; they are not. Enforced rules include model chain shape (`docs/plans/project_requirement/finsight_config_switches.md:254-256`), approved model list (`:253`), reader registration (`:252`), first-token/backup timing (`:265-266`), upload types (`:291`), delta-tracking/chunking rules (`:292`, `:295`) and price-table checks (`:303`). Not enforced, absent or different include: SnapStart/keep-warm requirements (`:249-250`), WAF resource existence as a config check (`:251`), golden-set gates for fallbacks, embedding changes, rerank-size changes and evidence-score changes (`:257-258`, `:270`, `:281`, `:296`, `:301`), `scan_reader: none` producing a clear rejection (`:248` — runtime falls back to the primary reader instead), `auth.role_cache_seconds` / `refresh_token_days` ranges (`:275-276`), the `max_parent_tokens` upper bound (`:297`), and the privileged-role cache rule (`:282` — measured against 3600, not 60). Guardrails that do exist live outside config: cache-key tests (`tests/security/test_cache_keys.py:46-112`), input-gate-before-model ordering in the application flow, and onboarding partition checks in the upload path.

---

## 6. Scope implemented differently, deferred or added

### 6.1 API

- **Action-based document lifecycle.** `POST /documents` dispatches `list`, `recycle`, `delete`, `restore`, `purge`, etc. instead of separate REST endpoints (`src/finsight/entrypoints/api/documents.py:283-297`, `:770-777`). Plans describe "document library and lifecycle endpoints" generically (`docs/plans/phase1/phase1_mvp_plan.md:145`).
- **Question surface has aliases.** `/ask`, `/qa`, `/question`, `/questions` (`src/finsight/entrypoints/api/ask.py:59-63`, `:444-459`; `src/finsight/entrypoints/api/app.py:116-118`). The plan names only a question endpoint (`docs/plans/phase1/phase1_mvp_plan.md:147`).
- **Not mounted / deferred despite handler code or plan claims:**
  - No `/status` router is mounted, so ingestion/job status has no HTTP surface (`src/finsight/entrypoints/api/app.py:101-118`; planned at `docs/plans/phase1/phase1_mvp_plan.md:146`; claimed implemented at `docs/plans/phase1/phase1_reconciliation.md:71`).
  - Source-viewer GET handlers exist but no route decorators are mounted, while the UI calls them (`src/finsight/entrypoints/api/source_viewer.py:7-10`, `:42`, `:589-654`; `web/src/lib/api/events.ts:365-379`, `:400-414`). This is critical: the plan makes source retrieval a Phase 1 security gate (`docs/plans/phase1/phase1_mvp_plan.md:148`, `:159`, `:185`, `:228`). Treat the secured source-viewer HTTP surface as **outstanding as built**, and do not assume it is live in Phase 2.
- **Company onboarding is not public HTTP surface.** `POST /onboarding` and `GET /onboarding/companies` were removed in issue #425 together with the `entrypoints/api/onboarding.py` module and `_is_system_admin`. Onboarding is reachable only from the local platform tool, which builds `CreateCompany` through the composition root (`create_onboarding_use_case`), as `scripts/bootstrap/companies.py:52-69` already does. See the #425 note at the end of this file.
- **Added endpoints:** `/health`, `/ready`, current-user/users, threads, feedback/report-wrong-source (`src/finsight/entrypoints/api/app.py:87-126`; `web/src/generated/api.d.ts:7`, `:24`, `:245-330`, `:500-602`, `:1503-1554`). These are beyond the plan's contract list.
- **Users invitations are provider-delivered (issue #485).** `POST /users` creates the tenant row, provisions a Cognito account with a generated policy-compliant temporary password, links the provider `sub`, audits `user.invited`, and returns 201 only after the provider accepts the invitation. A delivery or identity-link failure permanently removes the half-created row and returns 502, so the same address can be retried. `POST /users/{user_id}/resend-invite` asks the provider to reissue, recreates a missing provider account when needed, and returns 204/404/409/502. The application no longer sends an invitation email from the users module; the provider's message is the credential. First authenticated current-user resolution promotes an invited row to active best-effort and audits `user.activated`; neither audit event records the address or the temporary password. (`src/finsight/entrypoints/api/_user_invitations.py`, `src/finsight/entrypoints/api/users.py`, `src/finsight/entrypoints/api/_current_user_activation.py`, `src/finsight/adapters/identity/cognito_user_provisioning_adapter.py`).
- **OpenAPI artifacts disagree.** The committed schema `docs/openapi.json` has 96 paths (verified 2026-11-21), matching the generated client `web/src/generated/api.d.ts` and enforced by `scripts/check_openapi.py:12-23`. The root `openapi.json` also has 96 paths but a different set: it still contains unmounted onboarding/source-viewer paths (`openapi.json:500`, `:525`, `:652`, `:719`). Trust `docs/openapi.json` plus the runtime app, not the root file.

### 6.2 UI

- The UI is **implemented**, contrary to `docs/plans/phase1/phase1_reconciliation.md:75`, `:317`, `:334`. Actual pages: `web/src/app/(app)/ask/page.tsx`, `web/src/app/(app)/documents/page.tsx`, `web/src/app/(app)/upload/page.tsx`, `web/src/app/(app)/page.tsx`, `web/src/app/(app)/permission-denied/page.tsx`, `web/src/app/(app)/settings/page.tsx`, `web/src/app/sign-in/page.tsx`.
- Auth as built uses a BFF session cookie and Cognito `USER_SRP_AUTH` kept out of the browser (`web/src/app/api/auth/sign-in/route.ts:40-80`, `web/src/lib/auth/cognito-identity-provider.ts:69-108`, `web/src/app/api/backend/[...path]/route.ts:22-49`) rather than direct browser Cognito integration (`docs/plans/phase1/phase1_mvp_plan.md:161`). The sign-in BFF also exposes `POST /api/auth/complete-password-reset` for the forced-new-password challenge (`web/src/app/api/auth/complete-password-reset/route.ts:39-68`) and the forgot-password flow as `POST /api/auth/forgot-password` / `POST /api/auth/confirm-forgot-password` (`web/src/app/api/auth/forgot-password/route.ts:14-42`, `web/src/app/api/auth/confirm-forgot-password/route.ts:14-42`). The forgot-password response is deliberately generic (same 200 body for known/unknown addresses) to avoid account enumeration (`web/src/app/api/auth/forgot-password/route.ts:26-41`).
- The sign-in page renders the forced password change and the forgot-password flow inline as client-side state, not as separate routes (`web/src/app/sign-in/sign-in-form.tsx:45-155`, `web/src/app/sign-in/new-password-form.tsx:53-149`, `web/src/app/sign-in/forgot-password-form.tsx:33-277`). The "Forgot password?" control is an anchor that toggles the inline flow (`web/src/app/sign-in/sign-in-form.tsx:178-185`), keeping the prototype contract (`prototype/login.html`).
- Sign-in route is `/sign-in`, not the UI standard's `/login` (`UI_STANDARDS.md:244` vs `web/src/app/sign-in/page.tsx:20-30`). Settings is a single permission-gated placeholder (`web/src/app/(app)/settings/page.tsx:11-19`). Dashboard, Charts and Reports are correctly absent (Phase 2/3, `UI_STANDARDS.md:254-256`, `:714`).
- `system_admin` has no `read` action in `config/permissions.yaml:78-80`, so it cannot open `/documents` (`web/src/app/(app)/documents/page.tsx:10-14`), despite the UI standard listing that page for all four roles with the qualifier "System Admin sees file details only" (`UI_STANDARDS.md:247`). Follow the as-built permissions matrix.
- Smaller UI-standard divergences: separate Ask + Stop buttons (`web/src/app/(app)/ask/ask-screen.tsx:692-697`) instead of one transforming button (`UI_STANDARDS.md:285`); generic filter chips instead of scope chips (`web/src/app/(app)/ask/ask-screen.tsx:698-700` vs `UI_STANDARDS.md:284`); plain `N sources` text (`web/src/app/(app)/ask/ask-screen.tsx:628-636` vs `UI_STANDARDS.md:296`); inline thumbs-down reasons (`web/src/app/(app)/ask/ask-screen.tsx:663-669` vs `UI_STANDARDS.md:297`); figures table lacks caption/units/period (`web/src/app/(app)/ask/ask-screen.tsx:638-654` vs `UI_STANDARDS.md:308-312`); source viewer uses `1 / N` + Prev/Next rather than a citation tablist (`web/src/components/ui/source-viewer.tsx:583-612` vs `UI_STANDARDS.md:337`). No explicit row-level View/Update button in the document library (`web/src/app/(app)/documents/documents-library.tsx:782-796`).
- Forgot-password UI copy and the reset-code/reset-done API messages come from the messages module (`web/src/lib/messages.ts:60-102`); the route handlers and client helpers do not own user-facing copy (`web/src/app/api/auth/forgot-password/route.ts:14-42`, `web/src/app/api/auth/confirm-forgot-password/route.ts:14-42`, `web/src/lib/auth/forgot-password-client.ts:41-78`).
- The user-supplied prototype lives at `prototype/`, not `docs/plans/ui/prototype/` as `UI_STANDARDS.md:11-13` says. Parent issue #345 declares `prototype/` the binding UI source; no agent-authored redesign.

### 6.3 Infrastructure and operations

- **Production is deployed; staging/dev are not.** The AWS infra plan scopes deployment to the `prod` environment only (`docs/plans/aws-infra-cicd-plan.md:6`, `:15`). `docs/deployment.md:3-9` records production deployed and `docs/runbook.md:3-7` records rollback verified. Dev/staging parameters were not created (`docs/deployment.md:146-147`).
- **Vercel frontend is not deployed.** The web workflow ends at `npm run build` (`.github/workflows/web.yml:1-49`); frontend deployment is Phase 2 (`docs/plans/aws-infra-cicd-plan.md:21`, `:92`) and is a live Phase 2 decision set (issues #358/#360, `docs/research/vercel-hobby-deployment.md`). The plan's verification checklist line 105 that folds `finsight.sahcreatives.com` into the AWS deploy conflicts with its own out-of-scope lines 6/21/92 — follow those.
- **Observability is CloudWatch-only on the pilot path.** Five degradation alarms, one dashboard and one-month log retention are deployed (`infra/cdk/stacks/observability.py:127-133`, `:145-275`, `:288-323`; `docs/deployment.md:484-487`). ADR-0006 records OTLP-to-CloudWatch plus structured JSON logs as the live alarm source (`docs/adr/0006-otlp-cloudwatch-logs.md:24-53`). The specifically planned **Neon storage metric check** (`docs/plans/aws-infra-cicd-plan.md:84`) is not implemented in the observability stack.
- **Operational dashboards/alarms exist despite Phase 1 D6** saying "no metrics store, dashboards ... alerts" (`docs/plans/phase1/phase1_mvp_plan.md:40`, `:183`). Read D6 as excluding *business* metrics/dashboards/forecasts, not operational CloudWatch alarms.
- **WAF is REGIONAL on API Gateway, not CloudFront**, and is off in every env (`infra/cdk/stacks/api_gateway.py:243-326`, `:249`; `docs/plans/project_requirement/finsight_config_switches.md:94-97`, `:330-331`). There is no CloudFront stack (`infra/cdk/app/app.py:92-134`). The comment in `infra/cdk/stacks/api_gateway.py:5` attributing WAF-off to ADR-0005 is wrong — ADR-0005 is about LLM content capture (`docs/adr/0005-llm-content-capture.md:1`).
- **KMS customer keys are not part of the pilot.** `key_mode: aws_managed` maps to S3-managed and AWS-managed encryption, with no KMS key (`infra/cdk/stacks/data.py:120-129`; `infra/cdk/config/envs.yaml:8`, `:37`, `:62`). The `kms_customer` path exists in code/tests only (`infra/cdk/stacks/data.py:130-142`). This refines the Phase 1 plan's literal "S3 ... KMS encryption" wording (`docs/plans/phase1/phase1_mvp_plan.md:131`).
- Deploy-workflow inconsistencies to be aware of: `FinSight-${CDK_ENV}-Network` is named unconditionally (`.github/workflows/deploy.yml:202`) although prod synthesizes no Network stack; `.github/workflows/release.yml:199-265` provides a second production deploy path without migrate/secret-sync/smoke steps; the production approval gate is "defined but disabled" (`docs/plans/aws-infra-cicd-plan.md:16`) while `docs/deployment.md:19-21`, `:119-123` disagree; and removal of old Network/NAT resources is a documented manual step (`docs/deployment.md:305-334`).

### 6.4 Deviations from the project statement and the HLD

The project statement (`docs/plans/project_requirement/finsightAI.md`) and the Phase 1 HLD (`docs/plans/architecture/phase1/finsight_mvp_hld.svg`) are the top-level parents. Both already narrow Phase 1 to ingestion plus cited Q&A (`docs/plans/project_requirement/finsightAI.md:80-88`; `docs/plans/architecture/phase1/finsight_mvp_hld.svg:4-5`). As built, that narrow reading wins; the broader parent text below is **not** implemented in Phase 1 and belongs to later phases owned by #345.

- **Deferred project-statement scope:** KPI tracking, dashboards/charts, forecasts/scenarios, anomaly/risk alerts, decision recommendations and scheduled reports are stated as objectives and requirements (`docs/plans/project_requirement/finsightAI.md:11-16`, `:20-27`, `:37-43`), but its milestone table places them in Phases 2–3 (`:84-86`). As built there is no business dashboard/chart/report screen (§6.2) and no business alerting — only operational CloudWatch alarms (§6.3).
- **No multi-agent system:** the project statement requires a LangGraph/LangChain supervisor routing to specialist agents (`docs/plans/project_requirement/finsightAI.md:47`), with agentic RAG in Phase 3 (`:86`). There is no LangGraph/LangChain usage under `src/finsight/`; the as-built question flow is the single pipeline drawn in the HLD (`docs/plans/architecture/phase1/finsight_mvp_hld.svg:124-166`).
- **Golden-set release gate not machine-enforced:** the project statement requires a 100+ question golden set, ≥95% numeric accuracy and automatic per-release gating (`docs/plans/project_requirement/finsightAI.md:65-68`); the HLD says a score drop blocks release (`docs/plans/architecture/phase1/finsight_mvp_hld.svg:211-217`). As built, golden-set change gates are absent from config (§5).
- **Residency is in-region US, not in-country:** the project statement requires in-country first with in-region fallback (`docs/plans/project_requirement/finsightAI.md:56`), repeated in the HLD (`docs/plans/architecture/phase1/finsight_mvp_hld.svg:19`, `:224`). The pilot is deployed in `us-east-1` (`docs/deployment.md:29`) and `models.approved_models` lists only US regions (`config/schema.yaml:69-99`). Do not assume in-country data residency in Phase 2 designs; escalate it.
- **HLD infrastructure specifics not built as drawn:** CloudFront + WAF edge (`docs/plans/architecture/phase1/finsight_mvp_hld.svg:22`) — no CloudFront stack and WAF is off and attached to API Gateway (§6.3); SnapStart "on" with weekly republish and keep-warm pings (`:39`, `:58-63`) — `snapstart_enabled` defaults false (`src/finsight/core/config/models/lambda_config.py:7`) and those controls are not implemented (§5); Aurora Serverless per cell (`:175`) — Neon pilot and a provisioned-only Aurora path (§3); S3 encrypted with KMS (`:181`) — S3-managed encryption in the pilot (§6.3); X-Ray tracing every step (`:203`) — no X-Ray instrumentation in application code, tracing is OTLP spans to CloudWatch Logs (`docs/adr/0006-otlp-cloudwatch-logs.md:24-53`); "test, staging, then production" (`:221`) — production-only automatic deployment (§6.3).
- **HLD functions deferred or unmounted:** the Status function (`docs/plans/architecture/phase1/finsight_mvp_hld.svg:46-48`) has no `/status` route, and the Source viewer function (`:54-56`) has handler code but no mounted routes (§6.1).
- **HLD upload form already matches:** "Category, upload type (New, Update)" (`docs/plans/architecture/phase1/finsight_mvp_hld.svg:79`) agrees with §2 — recorded here as alignment, not a deviation.

---

## 7. Stale documents (do not treat as as-built truth)

These records contradict the code or newer decisions. They are listed so agents notice the conflict; parent plans are **not** edited here.

| Record | Stale claim | As-built evidence |
| --- | --- | --- |
| `docs/plans/phase1/phase1_reconciliation.md:75`, `:317`, `:334` | UI not implemented | pages under `web/src/app/` |
| `docs/plans/phase1/phase1_reconciliation.md:68`, `:71`, `:73` | Onboarding, status, source viewer implemented | routers not mounted (§6.1) |
| `docs/plans/phase1/phase1_reconciliation.md:84`, `:202-217`, `:139` | Infra partially deployed; all pilot values/64 rules enforced | `docs/deployment.md:3-9`; §5 |
| `infra/cdk/README.md:3-5`, `:45-48`; `infra/README.md:17-28`; `docs/adr/0002-infrastructure-as-code.md:4`, `:19` | Scaffold only; deploy workflow not implemented | `.github/workflows/deploy.yml`; `docs/deployment.md:3-9` |
| `docs/adr/0006-otlp-cloudwatch-logs.md:60-63` | OTel SDK not vendored | `scripts/build_lambda.py:60-72`; traces at `docs/deployment.md:484-487` |
| `UI_STANDARDS.md:716` | API `upload_type: delete` | ADR-0004; §2 |
| `UI_STANDARDS.md:11-13` | Prototype under `docs/plans/ui/prototype/` | `prototype/` (user-supplied, binding) |
| root `openapi.json:500`, `:525`, `:652`, `:719` | Onboarding/source paths mounted | `docs/openapi.json`; runtime app |

---

## 8. How to use this addendum

1. Read the parent plans for scope and architecture, then this addendum for the current baseline, before touching Phase 1 behaviour.
2. Plan changes against the as-built values and paths recorded here (Neon on the pilot path, `switches.*` keys, `new`/`update` upload only, document-library lifecycle, action-based `POST /documents`, mounted API surface from `docs/openapi.json`), unless doing so would breach a binding policy or a parent plan — in which case stop and escalate.
3. Do not "restore" a parent-plan behaviour listed here as a deviation without an explicit decision and a new ticket. Do not edit the parent plans to make them match the code.
4. When the code changes, update this addendum in the same PR so it stays the as-built truth.
5. `AGENTS.md` links to this file from its Implementation pre-flight section. The Phase 2 spec (`docs/plans/phase2/phase2_spec.md`, produced by issue #360) is required to link here in its "Deviations addendum reference" section; that file does not exist yet and is owned by #360.

---

## 9. Verification notes

- This addendum is documentation only: no adapter code, schema or config value was changed, and no parent plan document was edited.
- Line numbers in `UI_STANDARDS.md` and the root `openapi.json` are quoted as observed on 2026-11-21. `UI_STANDARDS.md` is user-modified in the working tree, so locate the quoted phrase if an anchor has drifted.

## Profile API (issue #409) accepted trade-offs

1. Profile orchestration remains in the entrypoint, matching the existing users and notifications endpoints rather than moving into `application/`. This deviates from `CODING_STANDARDS.md` §3 but keeps the codebase consistent.
2. The new `identity_directory` switch's values ship in the same change as the code, because there is no prior value to flip in a separate release.
3. A second `VerificationCodeSender` port was added so SES email delivery follows the existing port/adapter rule; the issue's "one port" wording is satisfied through the identity directory, which delegates to the sender.
4. The API Lambda execution role now grants the Cognito admin actions the identity-directory adapter calls (`AdminGetUser`, `AdminUpdateUserAttributes`, `AdminCreateUser`, `AdminConfirmSignUp`, `AdminAddUserToGroup`), scoped to the Auth stack's user-pool ARN (`infra/cdk/stacks/compute.py`). The grant was missing in production, where the only symptom was `502 {"detail":"Profile service is unavailable."}` on `GET`/`PATCH /profile`: the approved 502 copy replaces the provider message, so `_profile_errors` also logs `Profile provider call failed (<type>).` without the raw message.
5. `CognitoIdentityDirectory._get_attributes` reads `AdminGetUser`'s `UserAttributes` member, matching the provider response (`AdminGetUser` uses `UserAttributes`; `ListUsers` `Users[]` entries use `Attributes`; `AdminCreateUser` uses `User.Attributes`). The contract stub previously returned `Attributes`, so the wrong key passed CI and every live `/profile` call failed with `AuthenticationError: Authenticated identity is not known.` once the IAM grant above let the call reach Cognito.
6. The API Lambda handler runs every invocation on one long-lived event loop (`_event_loop` in `src/finsight/entrypoints/api/main.py`) instead of `asyncio.run` per event. The cached composition container holds loop-bound async resources (asyncpg pool connections, locks), so a fresh loop per invocation left them attached to a dead loop and warm DB-backed calls failed with `another operation is in progress` / `attached to a different loop`. Do not switch the handler back to `asyncio.run`.

## Company Admin profile, permissions and notification deviations (2026-12-11)

These changes were requested after live production feedback from a Company Admin account. They supersede the earlier read-only Company field described in `UI_STANDARDS.md` §8.1 ("Company (read only)") for Company Admin only; the field stays read-only for every other role.

1. **Company name is editable by Company Admin.** `PATCH /profile` now accepts an optional `company_name` alongside the optional `name` (`src/finsight/entrypoints/api/update_profile_request.py`). The endpoint requires the `manage_settings` role action before calling `CompanyRepository.update_company`, writes a `company.name_changed` audit event with no old/new values, and returns the updated profile (`src/finsight/entrypoints/api/profile.py`, `_profile_name_updates.py`, `_profile_audit.py`). Other roles receive `403`. The Profile pane shows an editable Company field only for `manage_settings` holders and hides the lock line for them; role remains read-only for everyone because roles are still assigned by an administrator (`web/src/app/(app)/settings/pane-profile.tsx`, `use-profile-editor.ts`). After a rename the pane calls `router.refresh()` so the server-rendered sidebar picks up the new name.
2. **The sidebar shows the company name, never the company id.** `GET /me` now resolves `company_name` through the composition root's company repository when the request context does not carry a display name, matching the Profile endpoint (`src/finsight/entrypoints/api/_current_user_1.py`). The company id remains only as the final fallback when no company record can be read. Because `/me` resolves the name per request, a Company Admin rename propagates to every role in the company on their next request; the BFF session stores tokens, not the rendered user payload (`web/src/lib/auth/session-service.ts`).
3. **Company Admin permissions are corrected.** `config/permissions.yaml` now grants `company_admin` `["manage_users", "manage_settings", "view_audit_log", "view_documents"]`: Documents is visible read-only, and `view_cost` is Executive Leadership only. This removes the stale `view_cost` grant and lets the sidebar render Documents instead of "You don't have access to this." The backend list/get document actions remain unguarded while delete/restore/purge stay guarded, so `view_documents` is a UI capability and write actions remain forbidden.
4. **Notification toggles follow capability.** The Notifications pane hides `ingestion_complete` and `job_failed` from roles without `upload`, and hides `dashboard_stale` from roles without `read`/`dashboard_view`; `weekly_digest` stays for all (`web/src/lib/auth/permissions.ts`, `web/src/app/(app)/settings/pane-notifications.tsx`). Stored preferences are unchanged; only the rendered toggles are filtered.

## Settings Users and Audit log API integration (issue #411) accepted deviations

1. Permanent user deletion was out of scope at the time of issue #411. `DELETE /users/{user_id}` is now soft deactivation: it sets `status = 'inactive'` and leaves the row in place so prior Audit log history stays attributable (`src/finsight/entrypoints/api/users.py:183-212`; `src/finsight/domain/ports/user_repository.py:65-72`; `src/finsight/adapters/repositories/user_repository.py:42-43`, `:398-410`). Reactivation reuses `PATCH /users/{user_id}` with `status: 'active'` (`src/finsight/entrypoints/api/users.py:128-180`). **Superseded 2026-12-11:** a separate permanent-delete action for inactive users was added; see "Users pane display, activity and permanent deletion" below.
2. The prototype's privileged-role MFA policy toggle remains prototype-only. It stays as the static, always-on visual switch drawn by the prototype (`web/src/app/(app)/settings/pane-users.tsx:331-343`); there is no backend contract, persisted setting or config switch behind it (`docs/openapi.json`). This does not change the configured MFA policy or `config/permissions.yaml`.
3. Users and Audit log snapshots were recaptured against the no-backend development seeds after the API wiring, with only their six PNGs and `web/snapshots/APPROVALS.md` rows updated. A live API continues to win over those seeds.
4. Source-view audit rows capture the approved identifier-only actor fallback (`User {user_id}`) at write time because the source-viewer context carries a user id but no display name. Profile-driven `user.*` events carry the user's name and email. Rows written before the display fields existed keep the same non-leaking identifier fallback on read, unless a `users` row is linked to the stored actor id (see the 2026-12-12 entry below).

## Users pane display, activity and permanent deletion (2026-12-11)

Live feedback after invitations went out: an invitee who signed in and set a name still appeared in Settings → Users with a blank name and "Never" for Last activity. A Company Admin also needed to remove old inactive rows so the seat and the address could be reused. Item 1 of the issue #411 section above is superseded by this section.

1. **User reads select every display column.** `get_user`, `get_user_by_email` and `list_users` in `src/finsight/adapters/repositories/user_repository.py` built their own narrow `SELECT` lists that omitted `name`, `identity_id` and `photo_key`. The row mapper defaulted those to empty, so the list endpoint returned `name: ""` (which the pane renders instead of the email fallback) and `is_current_user` fell back to row-id matching. All three reads now select `_SELECT_COLUMNS`, and `tests/unit/adapters/test_user_repository_sql.py` locks the columns so the in-memory contract suite cannot hide the omission again.
2. **`GET /me` records last activity.** `update_last_active` used to be called only from the admin-only `GET /users` handler, and it stamped the *caller's* row. Non-admin members never opened Settings, so their `last_active` never advanced. `_record_activity` in `src/finsight/entrypoints/api/_current_user_profile.py` now stamps the resolved caller row on every `/me` resolution. It is best-effort (a failed write is logged by exception type and never blocks sign-in), carries no configuration and stores no new data.
3. **Inactive users can be permanently deleted.** `DELETE /users/{user_id}/permanent` (operation id `permanently_delete_user`) removes the row and the provider account, freeing the seat and the address for a new invitation (`src/finsight/entrypoints/api/users.py`, `_user_deletion.py`). Only `status = 'inactive'` rows qualify; active, invited and self targets return `409` without touching the provider. The provider account is deleted first through `CognitoUserProvisioning.delete_user` (Cognito `AdminDeleteUser`, idempotent when the account is already gone; the development recorder mirrors it), so a surviving account can never block a later invite. Provider failure returns a generic `502` with the cause logged by type only. The deployment role gains `cognito-idp:AdminDeleteUser` scoped to the Auth stack's user pool (`infra/cdk/stacks/compute.py`), and a `user.deleted` audit entry records the role and opaque ids without the address. The Users row menu offers "Delete user" only on inactive, non-self rows, behind a destructive confirm dialog (`web/src/app/(app)/settings/pane-users.tsx`, `web/src/lib/messages.ts`). No database migration was needed: `users` already had the columns and the hard-delete method. No config switch was added; this is a single user-facing action with no second supported runtime path, and rollback is the revert commit.
4. **Contract artifacts were regenerated.** `docs/openapi.json` and `web/src/generated/api.d.ts` include the new path, and `tests/contract/test_users_endpoint.py` covers 204/404/409/502, company scoping, address reuse, audit failure and provider-failure non-leakage.

## Account deactivation, reactivation and role propagation (2026-12-12)

Live feedback: a deactivated user could still sign in, and a role change did not take effect even after the advertised 60 seconds. Both were application-level writes only. These notes are the as-built behaviour; no database migration or config switch was added.

1. **Deactivation disables the provider account.** `DELETE /users/{user_id}` (and `PATCH /users/{user_id}` with `status: 'inactive'`) now calls `CognitoUserProvisioning.disable_user` (Cognito `AdminDisableUser`, then a best-effort `AdminUserGlobalSignOut`) before the row is soft-deleted (`src/finsight/entrypoints/api/users.py`, `_user_account_state.py`, `src/finsight/adapters/identity/cognito_user_provisioning_adapter.py`). A provider failure returns a generic `502` and leaves the row active, so the Users pane can never show "Inactive" for an account that still signs in. A provider account that is already gone is treated as nothing left to block, and the row still becomes inactive.
2. **Reactivation enables the provider account.** `PATCH /users/{user_id}` with `status: 'active'` calls `enable_user` (`AdminEnableUser`) before the row is updated. A missing account or provider failure returns `502` and keeps the row inactive, because enabling is the only way reactivation can restore sign-in. Already-issued access tokens are not revoked by Cognito, so the API-level checks in item 3 end a live session immediately; refresh/sign-out completes the provider-side story.
3. **The linked row is authoritative for role and status on every request.** `ActionPermission` and `AuthenticatedPrincipal` (`src/finsight/entrypoints/api/action_permission.py`) and `GET /me` (`_current_user_1.py`) now resolve the caller's linked row through `effective_identity.resolve_effective_role` and use its role instead of the token's `cognito:groups`/`custom:role`. A row with `status = 'inactive'` is refused with `403` even when the token is still valid. When no linked row or repository is available the verified claim remains the fallback, so forged role headers still never win. This makes a Company Admin role change visible on the next request rather than at token refresh; the guide's 60-second propagation promise is now an upper bound on the provider/token side only.
4. **A role change also moves the provider role.** After the row update, `update_user` calls `CognitoUserProvisioning.update_role`, which lists the account's groups, removes the stale application role group(s), adds the new one and rewrites `custom:role` (`cognito_user_provisioning_adapter.py`, `_user_account_state.py`). This is best-effort: the row is already authoritative (item 3), so a provider hiccup is logged by exception type and never reverts the confirmed change. Unrelated group membership is preserved because only configured application roles are removed.
5. **No provider text, address or password is returned.** The new endpoint paths reuse the existing generic `502` details and log only opaque ids and exception types. The development recorder mirrors disable/enable/role update so local flows keep working without AWS.
6. **IAM grants were extended.** The API Lambda's user-pool policy adds `AdminDisableUser`, `AdminEnableUser`, `AdminUserGlobalSignOut`, `AdminListGroupsForUser`, `AdminRemoveUserFromGroup` and `AdminUpdateUserAttributes`, still scoped to the Auth stack's pool (`infra/cdk/stacks/compute.py`).
7. **Role cache deviation remains open.** The Config Switch Guide's `auth.role_cache_seconds: 60` still does not exist; only `caches.role_cache` (TTL 3600) is typed and no role-cache port/adapter is implemented (already recorded in §5). This change therefore performs the authoritative role/status lookup on every authenticated request, which is the privileged-role behaviour the guide requires, at the cost of one repository read per request. Adding the cache is a separate change and must not weaken the deactivation check.
8. **No config switch was added.** The switch rules apply to behaviour with two supported runtime paths; provider account state is a single path with no fallback that would remain safe. Disabling the provider account is the only way to satisfy "inactive means cannot sign in", and rollback is the revert commit.
9. **Settings confirmation toast icon.** The inline check SVG in `pane-users.tsx` and `pane-profile.tsx` lacked a `viewBox`, so the 24-unit path was clipped in the 16px viewport; both now declare `viewBox="0 0 24 24"`, locked by `web/test/settings-toast-icon.test.ts`.
10. **Self-deactivation also matches the provider subject.** Production principals carry the Cognito subject in `x-user-id` while the Users row is addressed by its own id. `_check_self_action` compared only the row id, so a Company Admin could target their own row and disable the provider account behind their live session. It now also compares the row's `identity_id`, and `DELETE /users/{user_id}` resolves the row before the check (`src/finsight/entrypoints/api/user_helpers.py`, `users.py`). A self target still returns the existing `409` and never reaches the provider.
11. **Audit rows render the person, and account-state changes are recorded.** User-management events store the caller's provider subject in `audit_logs.actor_id` while self-service events store the `users` row id, and the reader resolved names by row id only, so invites, role changes and deactivations rendered as `User <subject>`. `PostgresAuditLogRead` now fills a missing `actor_display_name` from the `users` row linked by either identifier, scoped to the entry's company; a name captured at write time still wins, and an unlinked actor keeps the identifier-only fallback (`src/finsight/adapters/audit/postgres_audit_log_read.py`, `_actor_name_lookup.py`). `DELETE /users/{user_id}` and `PATCH /users/{user_id}` with a status change now append `user.deactivated` / `user.reactivated` best-effort, carrying the role and opaque ids but no address or credential (`_user_lifecycle_audit.py`, `users.py`); audit failure never undoes the confirmed state change. No migration was needed.
12. **The Users header shows the API's seat usage.** The pane rendered `users.length` from the fetched list while the backend enforces `seat_usage` (`count_all_users`), so a filtered or partial list would silently change what "N of M users" means. The header (and the "Maximum reached" state) now renders the response's `seat_usage`, falling back to the list length only while no response exists (`web/src/app/(app)/settings/pane-users.tsx`). The production count itself was already correct for the reported company; this removes the drift, not the number.

## Public onboarding endpoint removed (issue #425)

1. `POST /onboarding` and `GET /onboarding/companies` were removed from the public API together with `src/finsight/entrypoints/api/onboarding.py` (including `_is_system_admin`) and the `get_onboarding_use_case` provider. The paths are no longer mounted, so the ASGI app answers `404`.
2. Onboarding remains reachable only from the local platform tool. The tool builds `CreateCompany` through the composition root (`finsight.composition.create_onboarding_use_case`), as the test bootstrap already does (`scripts/bootstrap/companies.py:52-69`).
3. No config switch was added. The switch rules govern behaviour that keeps two supported runtime paths; a public endpoint that creates tenants is not such a behaviour, and a flag would leave the vulnerable route deployed until a second release. Rollback is the revert commit.
4. Audit check on 2026-12-04: the production API Gateway access log retains 30 days but records the route key (`ANY /{proxy+}`), not the request path. CloudWatch Lambda logs for `/aws/lambda/finsight-prod-api` contain six `/onboarding` requests, all on 2026-12-03 with `company_id=smoke-test-readonly-tenant` and the same user id: `GET /onboarding/companies` returned 404 twice, and `POST /onboarding` returned 404, 403, 500 and 403. No request returned 201. The deployed Lambda at that time still carried the routes from PRs #421/#423, so deploying this removal is the actual production fix.

## Vercel web runtime identity and session table key (issue #475)

1. Phase 2's ADR-0015 sync contract listed eight SSM keys. Production sign-in
   failed because the BFF's DynamoDB session store had no credentials, so the
   contract now has a ninth key, `WEB_SESSION_ROLE_ARN`, and a tenth,
   `WEB_LOG_GROUP`, both published by `WebLoggingStack` at
   `/finsight/{env}/web/`. They are identifiers, not credentials, so readable
   encrypted Config remains valid. The full ruling is the amendment appended to
   `docs/adr/0015-vercel-cutover-secrets-logging-and-previews.md`.
2. One Vercel-OIDC role now serves both log forwarding and session storage.
   `finsight-{env}-web-runtime` keeps the log-group grants and adds
   `dynamodb:GetItem`/`PutItem`/`DeleteItem` on the sessions table. The BFF
   assumes it per operation from `x-vercel-oidc-token`
   (`web/src/lib/aws/vercel-identity.ts`); `DynamoSessionStore` refuses to fall
   back to ambient credentials.
3. `WebLoggingStack` was synthesized but never deployed: the prod deploy
   workflow omitted it, which is why no OIDC role or log group existed. The
   workflow now deploys it for prod only.
4. The OIDC trust moved to Vercel team issuer mode:
   `https://oidc.vercel.com/fin-sight10` with audience
   `https://vercel.com/fin-sight10`. The earlier values
   (`https://oidc.vercel.com` for both) could not match a real token.
5. `finsight-{env}-sessions` is keyed by `session_id` alone. The store reads and
   deletes with only the opaque cookie value, so `company_id` stays a plain
   attribute instead of a sort key. The prod table was empty and was recreated.
6. `make preflight` remains the gate; the only new runtime failure mode is a
   startup error when `SESSION_STORE=dynamodb` and `WEB_SESSION_ROLE_ARN` is
   absent, which is intentional (fail loudly instead of a request-time 503).
7. Log forwarding is scheduled with `after()`, and its callback must return the
   forwarding promise. The first version used `void forwardBffLog(...)`, so
   `waitUntil` had nothing to await and Vercel ended the invocation before the
   STS exchange and OTLP POST. The callback now awaits delivery.
8. The CloudWatch Logs OTLP endpoint rejects a POST whose log stream does not
   exist and does not create one. The BFF creates `web-prod-bff` idempotently
   before the first POST in each instance, using the role's existing
   `logs:CreateLogStream` grant. After this, live records appear in
   `/aws/finsight/web-prod` with only the eight allow-listed fields.

## Step Functions step handoff and durable artifacts (issue #513)

1. **As built, each step returns a JSON-safe handoff payload, not its live
   objects.** `_handoff_result` projects the worker response onto identifiers
   and counters and drops document content (`reader_result`, `text`, `chunks`,
   `vectors`, `metrics`, live entities): `src/finsight/application/ingest_document/pipeline_step_worker.py:421-477`.
   Read reports `text_length`/`metric_count`, delta reports `page_count`, chunk
   reports `chunk_count`/`changed_count`, embed reports `embedded_count`, and
   save/cascade report their existing counters. Span attributes are read from
   those scalars (`:178-196`, `:1101`) so observability loses no signal.
2. **Identifiers are repeated on every step result and recovered from a nested
   `state`/`context`.** `_execute_request` resolves company/document/version/key
   from the request, `state`, `context` and kwargs in that order, with top-level
   fields winning; key parsing remains the fallback (`:1122-1200`). The handoff
   `context` is a plain identifier mapping, never a `StepContext` instance.
3. **Artifacts are durable, keyed by `version_id`.** `S3StateStore` writes the
   artifact bundle as JSON under `_pipeline_state/{version_id}.json` in the
   existing documents bucket (`src/finsight/adapters/state_store/s3_state_store.py:140-217`).
   `build_state_store` selects it whenever `config.storage.documents_bucket` is
   set and falls back to `InMemoryStateStore` only when no bucket exists
   (`src/finsight/composition/state_store.py:8-27`). No new config switch was
   added: the bucket and `DOCUMENTS_BUCKET` already exist, and the ingestion
   Lambda role already has read/write on that bucket
   (`infra/cdk/stacks/ingestion_compute.py:97`,
   `infra/cdk/stacks/lambda_stack_base.py:128-131`, `:208-221`).
   Durable reads and writes fail the step rather than being swallowed: without
   the artifact bundle the next step cannot proceed, and Step Functions retries
   the task (`pipeline_step_worker.py:841-882`,
   `tests/unit/application/ingest_document/test_pipeline_durable_handoff.py`).
4. **Value objects are rebuilt after a store round-trip.** `ReaderResult` and
   `Chunk` are reconstructed from their JSON form in `_load_reader_data`
   (`pipeline_step_worker.py:258-330`, `:841-870`) so steps 2..n operate on the
   same types as an in-process run. Without this, chunking would treat the
   serialized reader result as text and drop page-numbered chunk entities.
5. The in-process pipeline still threads only `text_length`/`chunk_count`
   between steps and no longer looks for document text in handoff results
   (`src/finsight/application/ingest_document/ingestion_pipeline.py:10-25`,
   `:55-91`).

## Ask source viewer is now citation-driven (PR #555)

1. The Ask panel is no longer the static prototype placeholder. Its tablist is
   built from the citations streamed by `/ask`, and selecting a chip or tab
   fetches that citation via `GET /documents/{document_id}/citations/{citation_id}/source`
   (`web/src/app/(app)/ask/ask-screen.tsx`). Active chip/tab state stays in sync
   and `J`/`K` move between citations while the viewer is open.
2. Text/table rendering is shared with the standalone `SourceViewer` through
   `web/src/components/ui/source-viewer-content.tsx`; the Ask panel adds
   loading, unavailable, error/retry and no-content states. The standalone
   `web/src/components/ui/source-viewer.tsx` still uses the documented `1 / N`
   + Prev/Next footer rather than the prototype tablist, so that specific
   divergence in §6.2 remains.
3. Panel children no longer get a forced 480px minimum width
   (`web/src/app/globals.css`), which previously caused overflow at the
   901-1180px floating-panel width and with long source tables.

---

## KPI Ingestion Gap Fix (issue #562)

The Phase 2 KPI backend was not being populated because the ingestion pipeline
did not normalize extracted figures into `Metric` entities before persistence.
This fix inserts a normalization step between table extraction and metric
persistence, ensuring KPI materialization runs in the same transaction.

**Changes:**
- New config switch `metric_normalization.enabled` (defaults to `true`) in
  `config/schema.yaml`, `config/test.yaml`, `config/prod.yaml`
- New step `NormalizeMetricsStep` (`normalize_metrics_step.py`) with
  `from_config()` constructor
- New normalizer `MetricNormalizer` (`metric_normalizer.py`) with helper
  modules: `_metric_fields.py`, `_metric_table_extraction.py`,
  `_metric_text_extraction.py`, `_metric_evidence_extraction.py`
- Integration into `PipelineStepWorker._step_save` — normalization runs before
  `_persist_metrics` and before `_materialise_kpis`, in the same transaction
- `config/prod.yaml` now includes full `kpi:` section with all 10 codes,
  estimation methods, and tolerances
- Switch coverage tests added (`test_metric_normalization_switch.py`)
- Unit tests for normalization seam (`test_normalize_metrics_step.py`)
- Save-step tests updated to verify KPI materialization (`test_save_step.py`)

**As-built pipeline order remains:** `read -> delta -> chunk -> embed -> save -> cascade`
with metric extraction in read and persistence/KPI materialization in save.
The new normalization runs inside the save transaction.

---

## Structured answer blocks (issue #561)

`/ask` can return pre-computed `TextBlock`, `TableBlock`, and `ChartBlock`
entities alongside the legacy streaming text. All structured data is prepared
by the backend before generation; the model writes only explanatory text.

**Config switch:** `question_flow.structured_blocks_enabled` (default `false`)
in `config/schema.yaml` and `config/test.yaml`. Both paths are implemented and
tested (`tests/unit/switches/test_structured_blocks_switch.py`). With the switch
off, the legacy text-only path is used; no structured ports are constructed.

- **Owner:** Ask/Answer team.
- **Rollback:** set `question_flow.structured_blocks_enabled: false` and deploy.
  The legacy text path remains the default and is unaffected.
- **Release sequence:** ship code with the switch off, then enable it in a
  separate release after golden-set verification (per the Config Switch Guide,
  section 7).
- **Visibility:** the switch value is included in startup switch logging and
  trace tags via `_apply_switch_values`.
- **Ports:** `KpiPort`, `ChartPort`, `DocumentTablePort` are wired only when the
  switch is on; adapters resolve all dependencies through the composition root.
- **Cache:** structured answers use `format_version: 2`; a version mismatch is
  a cache miss. Cached answers deserialize back into `Answer` entities.
- **Tables:** ingestion normalizes header rows before persistence. When a reader
  leaves `headers` empty and stores labels in `rows[0]`, `resolve_headers`
  promotes the first row only when the signal is unambiguous; when headers are
  present, a duplicate first row is removed. Header resolution belongs to the
  normaliser alone: readers that do not mark header rows (pdfplumber, Textract)
  must not claim `rows[0]` as a header, which would silently drop it from
  single-row or text-first tables. Explicit `units`, `currency` and `period`
  values are preserved; values the source does not provide stay null rather
  than being inferred.
- **No invented chart data:** chart blocks are built only from non-empty
  Phase 2 datasets. The block builder does not add point-level
  `computation_status` or citations that the backend did not supply.
- **Backfill script:** `scripts/reprocess_documents.py` maps CLI environment
  aliases (`prod` -> `production`), resolves the configured page router/reader
  from the composition root, and accepts `--reader` to force a registered
  reader (for example `textract`) for scanned documents whose free OCR path
  returns text without table rows.
