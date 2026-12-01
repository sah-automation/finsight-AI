# Fix plan: real display names on Settings → Users and Audit log

Status: **Draft** — 2026-11-30. Prepared from diagnosis only; no application code was changed.

## 1. Symptom and evidence

Live app at `http://localhost:3000/settings#users` / `#audit`, signed in with the repository's development identities (credentials kept in env vars, redacted here):

| Pane | Observed | Expected |
| --- | --- | --- |
| Users | Bold user cell renders `admin` for `admin@testcompany.com`, although that user's stored name is `Priya Nair` | Stored name, with the existing "You" badge and email line unchanged |
| Audit log | Actor cell renders the API value exactly (control check green); the visible dev rows say `Bootstrap Auditor 0…9` because the bootstrap fixture writes those strings into `detail->>'actor_display_name'` | Actor name supplied by the audit row; no synthetic fixture identities in the dev view |

Tight feedback loop used (throwaway, outside the repo):

```
USERS RED: stored name "Priya Nair" rendered as "admin"
AUDIT control green: API actor "Bootstrap Auditor 0" → cell "Bootstrap Auditor 0"
exit=1
```

Deterministic across three consecutive runs, seconds-level, no route stubs: it signs in as the target user to read `GET/PATCH /profile`'s stored name, signs in as a System Admin, reads the rendered `<b>` in the Users row, and compares the first Audit cell with `GET /audit-logs?limit=1`.

Baseline before drafting: `make preflight` green (arch 188 passed / 1 skipped, unit 1289 passed, lint, strict mypy, import contracts, bootstrap parity).

## 2. Root cause (confirmed)

1. **Users name is dropped twice before it reaches the UI.**
   - `src/finsight/adapters/repositories/user_repository.py:344-355` — `list_users()` selects `id, company_id, email, role, mfa_status, status, last_active, created_at, updated_at`; it omits `name` and `identity_id`, even though `_SELECT_COLUMNS` at `:14-19` includes `name` and migration `0012_add_profile_fields.py` stores it.
   - `src/finsight/entrypoints/api/user_list_response.py:10-20` and `user_helpers.py:153-176` — `UserListItem` has no name field and the serializer does not copy `user.name`.
   - `web/src/app/(app)/settings/pane-users.tsx:37-39,450` — with no name on the wire, the bold cell uses `shortName(email)` = email local part. Dialog copy at `:294,646,653,662` uses the same helper.
2. **Audit is a write-time snapshot, not a read-time lookup.** `postgres_audit_log_read.py:211-228` reads `detail->>'actor_display_name'`; `pane-audit.tsx:207` renders it verbatim. The UI control is therefore correct. Names are absent/placeholder only where writers did not pass display fields (`application/delete_document/delete_document.py:909-938`, `application/onboarding/create_company.py:492-515`) or where dev fixtures inject synthetic values (`scripts/bootstrap/audit.py:34-48`).
3. **Accepted constraints.** `docs/plans/phase1/phase1_as_built_deviations.md:185` keeps source-view actor as `User {user_id}`; issue #411 keeps historical rows on an identifier fallback and forbids a read-side name lookup. Per the maintainer's decision, neither is changed here.

Rejected hypotheses: a UI-only bug (API truly has no name), a live-directory requirement (the chosen fallback is the existing email local part), and a naive audit join (Cognito `sub` vs internal UUID — no join is proposed).

## 3. Decisions settled with the maintainer

- Users rows with no stored name keep today's email-local-part fallback; no Cognito lookup on the Users path.
- Audit keeps the write-time snapshot design: fix write coverage and dev fixtures only; no backfill and no read-time join; source-view identifier fallback stays as documented.

## 4. Fix units — each red → green → `make preflight` → commit

### Unit 1 — repository returns the stored name (backend seam)

Extend `list_users()` in `src/finsight/adapters/repositories/user_repository.py:344-355` to select `name` (and `identity_id` for parity with `_SELECT_COLUMNS`), keeping RLS and tenant scoping unchanged.

- Red test first in `tests/contract/test_user_repository_contract.py`: seed two users in different companies, give one a name, assert the listed entity carries it and the other company's row is unaffected.
- Convention check: no new public class; no `os.getenv`/`os.environ`; `pytest tests/architecture -q` after editing.
- Commit only with preflight green.

### Unit 2 — Users HTTP contract carries `display_name`

- Add required `display_name: str` to `UserListItem` (`user_list_response.py:10-20`) with description "Display name; email local part when the directory has no name".
- Populate it in `_build_user_list_item` (`user_helpers.py:153-176`) as `user.name.strip()` or, when empty, the email local part. Keep `email` and `is_current_user` logic untouched.
- Regenerate both artifacts named by the plans: `docs/openapi.json` (`api:generate` source) and `web/src/generated/api.d.ts`; do not hand-edit them.
- Red tests in `tests/contract/test_users_endpoint.py`: named user → `display_name` equals the stored name; unnamed user → local-part fallback; second company isolation; OpenAPI schema asserts the field.
- Commit only with preflight green.

### Unit 3 — Users pane consumes `display_name`

- In `web/src/app/(app)/settings/pane-users.tsx`, change the bold cell at `:450` and the dialog interpolations at `:294,646,653,662` to use `row.display_name` (defensive `|| shortName(row.email)` is acceptable for pre-upgrade responses). Keep the email line, "You" badge, and all messages-file copy unchanged.
- Red browser test in the existing `web/e2e/settings-panes-parity.spec.ts` seam: update stub items with `display_name`, assert the bold cell equals that value rather than the email prefix. Add a live-path assertion in the #410 guard that the row name originates from the API response.
- Re-capture only the Users pane snapshots and add approval rows in `web/snapshots/APPROVALS.md`; no other pane's snapshots change.
- Commit only with preflight green plus `npm run typecheck` and `npm run lint` in `web/`.

### Unit 4 — Audit write coverage (bounded)

Keep the snapshot model. Where a writer already has a user entity/name, pass `actor_display_name` into the append call; where the context only has an id, keep the approved fallback rather than inventing a lookup.

- Touch only `application/delete_document/delete_document.py:909-938` and `application/onboarding/create_company.py:492-515` if their contexts can carry a display name without a new port or config; otherwise record them as "identifier fallback by design" in this plan's follow-up note and leave code alone.
- Do **not** change `application/source_viewer/steps/audit_step.py:108` (deviation `:185`).
- Red test at the existing write-adapter contract seam (`tests/contract/test_audit_log_contract.py`, `tests/contract/test_profile_endpoint.py` pattern): a named actor's row persists `detail->>'actor_display_name'`; a missing name persists the approved fallback.
- Commit only with preflight green.

### Unit 5 — Stop synthetic actor names in dev fixtures

- `scripts/bootstrap/audit.py:34-48`: replace `Bootstrap Auditor {index}` with a name from a seeded user (or the approved neutral fallback) while keeping the `live-guard-fixture` marker, distinct timestamps and cursor behaviour that #410 depends on.
- Update `tests/unit/scripts/test_bootstrap_audit_fixtures.py` and any e2e assertion that hard-codes the old string.
- This changes dev seed data only; production rows and historical fallbacks are untouched.
- Commit only with preflight green.

## 5. Explicit non-goals

- No read-time actor lookup, no audit backfill, no change to source-view actor fallback.
- No new Switch, config key or change to `config/permissions.yaml`; role visibility stays API-driven.
- No change to metering, Cost view, Profile, Notifications, permanent-deletion behaviour, or the never-switchable list.
- No new adapter class; module naming/one-public-class architecture gate still applies to any new file.
- No new snapshots beyond the Users pane, and no relaxation of the #410 live guard to make it pass.

## 6. Verification / completion

1. Re-run the throwaway loop: it must go green (bold cell equals stored name; audit control still green).
2. `make preflight` green after every unit and at the end.
3. Targeted `pytest tests/contract/test_users_endpoint.py tests/contract/test_user_repository_contract.py tests/contract/test_audit_log_contract.py tests/unit/scripts/test_bootstrap_audit_fixtures.py -q`.
4. Web: `npm run typecheck`, `npm run lint`, and the Settings pane parity spec plus the #410 live guard.
5. Delete the throwaway loop/env files from the approved temp directory; confirm no `[DEBUG-...]` markers remain (none were added).

## 7. Follow-up note

If real names are later required for source-view, delete/purge or onboarding rows, or for historical rows, that is a change to #411's accepted snapshot/fallback contract and to `phase1_as_built_deviations.md:185`. Per `AGENTS.md`, stop and escalate before implementing it; do not smuggle a read-side join into this fix.
