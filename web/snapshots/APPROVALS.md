# Snapshot approvals

Approved UI snapshots for the screens in this folder, captured at **390, 768 and
1280 px**. ADR-0014 and `docs/plans/phase2/phase2_spec.md` §5.2: visual acceptance
is token and structure parity plus human review — **there is no pixel-diff
threshold**.

Re-capture with:

```sh
cd web && npm run test:snapshots
```

Playwright drives `next dev` with the local mock identity provider and rewrites
every PNG below using the system Google Chrome. A re-captured PNG is unapproved
until its row is updated here.

| Screen | Folder | Widths (px) | Approver | Date | Browser |
| --- | --- | --- | --- | --- | --- |
| Sign in | `sign-in/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-24 | Google Chrome 158.0.8127.36 (macOS) |
| App shell (signed in, Ask) | `app-shell/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-24 | Google Chrome 158.0.8127.36 (macOS) |
| Access denied (forbidden URL) | `access-denied/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-24 | Google Chrome 158.0.8127.36 (macOS) |
| Upload | `upload/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-24 | Google Chrome 158.0.8127.36 (macOS) |
| Documents (library) | `documents/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-25 | Google Chrome 158.0.8127.37 (macOS) |
| Ask screen | `ask/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-25 | Google Chrome 158.0.8127.36 (macOS) |
| Settings (Profile pane) | `settings/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-26 | Google Chrome 158.0.8127.36 (macOS) |
| Settings (Users pane) | `settings-users/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-28 | Google Chrome 158.0.8127.37 (macOS) |
| Settings (Audit log pane) | `settings-audit/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-28 | Google Chrome 158.0.8127.37 (macOS) |
| Settings (Cost view pane) | `settings-cost/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-29 | Google Chrome 158.0.8127.37 (macOS) |
| Dashboard | `dashboard/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-26 | Google Chrome 158.0.8127.36 (macOS) |
| Charts | `charts/` | 390, 768, 1280 | Sonu Gupta (sah-automation) | 2026-11-27 | Google Chrome 158.0.8127.36 (macOS) |

Notes on these captures:

- All three run against the development mocks (`admin@testcompany.com` for the
  app shell, `restricted@testcompany.com` for access denied), so no backend or
  Cognito account is needed.
- `app-shell` is the signed-in Ask screen: at 390 and 768 the phone header and
  drawer chrome show, at 1280 the sidebar shows.
- `access-denied` is reached by signing in as a capability-free account and
  visiting `/ask`, which redirects to `/permission-denied`.
- `documents` renders the dev-seeded library (`web/src/lib/dev-mock-documents.ts`,
  the prototype's own rows) because no backend runs during the capture; a live
  API always wins over the seed. It shows the Library view at 8 documents with
  the Recycle bin switch reading (2).
- `settings` renders the Profile pane by default (`settings/`); the Users, Audit
  log and Cost view panes are captured in their own folders
  (`settings-users/`, `settings-audit/`, `settings-cost/`) by signing in as
  `sysadmin@testcompany.com` (the only dev identity with `manage_users`,
  `view_audit_log` and `view_cost`) and routing via hash
  (`/settings#users`, `/settings#audit`, `/settings#cost`). A live API always
  wins over the dev seed.
- `dashboard` renders the default 6-KPI layout, 2 trend cards and a variance card
  from dev-mock seed data (`web/src/lib/dev-mock-dashboard.ts`); the fingerprint
  poll pauses when the tab is hidden but runs during capture.
- `charts` renders the builder (trend/comparison/breakdown, metric, time range,
  periods) plus an empty output state until a chart is built; export buttons are
  present but no download is triggered in the capture.
- Screens delivered by later Phase 2 issues get their own rows here when their
  snapshots land.
