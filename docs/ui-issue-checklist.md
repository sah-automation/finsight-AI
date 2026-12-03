# UI Issue Checklist Template

**Use this checklist when filing or reviewing any UI issue.** Every checkbox must be ✅ before the issue is ready for development. The agent will use this as its acceptance criteria.

---

## 1. Prototype Reference

- [ ] **Prototype file(s) identified** — List the exact `prototype/*.html` and `prototype/*.js` files that govern this screen/feature.
- [ ] **Prototype location(s) specified** — Point to the exact section/line in the prototype (e.g., `ask.html:107` for composer, `shell.js:87` for search box).
- [ ] **Prototype-only elements listed** — Identify what must NOT ship (e.g., "Preview as" box, "State" dropdown, "Sign in as" box).

---

## 2. Visual Parity Checklist (element-by-element)

### Layout & Structure
- [ ] DOM hierarchy matches prototype (same semantic elements in same order)
- [ ] Grid/flex layout structure identical (sidebar width, column max-width, composer pinned)
- [ ] Responsive breakpoints match (380, 640, 900, 1180, 1280)

### Icons
- [ ] Every prototype icon stroke path exists in app (17 icons: chat, doc, upload, gear, chev, dash, chart, rep, lock, menu, search, x, send, stop, copy, thumb-up/down, info)
- [ ] No third-party icon set used where prototype has its own shape
- [ ] Icon sizes: 16px default, 24px avatar, 32px drawer/icon-buttons, 44px touch targets

### Text Copy (exact match)
- [ ] All user-facing strings match prototype verbatim (including punctuation, curly quotes, apostrophes)
- [ ] Placeholder text exact (e.g., "Ask about your documents" not "Ask a question...")
- [ ] Empty state headings exact (e.g., "What would you like to know?")
- [ ] Error/informational messages from approved messages table (section 12)

### Colours & Tokens
- [ ] All colours use CSS tokens from `prototype/styles.css` (token parity test passes)
- [ ] No raw hex/rgb values in components
- [ ] Spacing/radius/elevation tokens match prototype 4px grid

### Typography
- [ ] Type scale tokens match prototype (11/16, 12/16, 13/18, 14/20, 16/24, 18/26, 24/30)
- [ ] Tabular-nums on all numbers
- [ ] Inter font self-hosted, fallback stack correct

### Component Sizes
- [ ] Buttons: 36px desktop / 44px phone
- [ ] Inputs: 40px desktop (14px text) / 44px phone (16px text)
- [ ] Icon buttons: 32px square desktop / 44px square phone
- [ ] Sidebar links: 36px desktop / 44px phone

---

## 3. Behavioural Parity

### Interactions
- [ ] `Cmd/Ctrl+K` opens command menu
- [ ] `?` opens shortcuts dialog
- [ ] `Esc` closes panels/drawers/dialogs, returns focus
- [ ] `/` focuses question box (Ask)
- [ ] `J`/`K` navigate citations in source viewer
- [ ] Click outside / scrim tap closes overlays
- [ ] Focus trapping in dialogs/drawers/sheets
- [ ] Focus returns to trigger on close

### States (all must have implementation + test)
- [ ] Loading / skeleton
- [ ] Empty
- [ ] Error (approved message only)
- [ ] Success
- [ ] Streaming (if applicable)
- [ ] Disabled (only for non-access reasons)

### Access Control
- [ ] Controls absent from DOM when API denies access (not just hidden)
- [ ] Direct URL to forbidden page → access denied screen
- [ ] No role-based branching in components

---

## 4. Required Tests

- [ ] **Unit tests** (Vitest + RTL): component renders, interactions, accessibility
- [ ] **Token parity** (`npm run test:unit`): all CSS tokens match prototype
- [ ] **Prototype contract** (`npm run test:proto-contract`): DOM structure, text, SVG paths, icon refs match
- [ ] **Visual regression** (`npm run test:visual-regression`): pixel diff ≤ 2% at 390/768/1280px
- [ ] **Snapshots** (`npm run test:snapshots`): approved PNGs in `web/snapshots/` with `APPROVALS.md` entry
- [ ] **Architecture tests** (`pytest tests/architecture`): layer boundaries, invariants

---

## 5. Dev / Snapshot Environment

- [ ] Dev-mock users seeded for every role state needed (e.g., `restricted@testcompany.com` for access denied)
- [ ] Dev server runs on port 3210 with `SESSION_STORE=memory`, `SESSION_COOKIE_SECURE=false`
- [ ] Playwright uses system Chrome (`channel: 'chrome'`)
- [ ] Snapshots captured at 390, 768, 1280px (no pixel-diff threshold; human re-approves)

---

## 6. Sign-off

| Role | Name | Date |
|---|---|---|
| Developer (implements) | | |
| Reviewer (verifies prototype parity) | | |
| Approver (signs off snapshots) | | |

---

## Quick Reference: Prototype Files by Screen

| Screen | Prototype Files |
|---|---|
| Sign in | `login.html`, `styles.css` |
| Ask | `ask.html`, `styles.css`, `shell.js` |
| Access denied | `not-allowed.html`, `shell.js` (`FS.deny`) |
| App shell | `shell.js`, `styles.css` |
| Documents | `documents.html`, `styles.css` |
| Upload | `upload.html`, `styles.css` |
| Settings | `settings.html`, `styles.css` |
| Dashboard | `dashboard.html`, `styles.css`, `charts.js` |
| Charts | `charts.html`, `styles.css`, `charts.js` |
| Reports | `reports.html`, `styles.css` |

---

**Rule:** If a checkbox cannot be ✅, the issue is **not ready** — escalate for clarification rather than guessing.
