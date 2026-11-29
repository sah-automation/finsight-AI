/**
 * Settings pane parity — Users / Audit log / Cost view panes in
 * `web/src/app/(app)/settings` vs `prototype/settings.html`.
 *
 * The prototype is the binding visual source (phase2_spec §5, UI_STANDARDS §8):
 * each pane is a `.pane.on` whose direct children are `.ph` (header row), then
 * `.seats` / `.card` / `.fcard` / `.tw` / `.fl` / `.actions` / `<p class="hint">`
 * in prototype order, with no `.settings-card` wrapper and no duplicate header.
 *
 * This spec is the feedback loop for those three panes. It loads the prototype
 * HTML and the running app at the same viewport, reads the computed styles and
 * boxes of the same elements from both, and diffs them — so it goes red when a
 * pane's header, seat grid, tables, hints or structure drift from the prototype
 * at any width.
 *
 * Prototype role is forced to `admin` (shell.js defaults to `'fin'`, which
 * hides the Users, Audit log and Cost view panes).
 *
 * Runs against the dev server on port 3000 (reuse the locally running server
 * via SNAPSHOT_PORT=3000).
 */

import path from 'node:path';
import { expect, test, type Page } from '@playwright/test';

const PROTO_DIR = path.join(__dirname, '..', '..', 'prototype');
// Must be `localhost`, not `127.0.0.1`: only `localhost` hydrates.
const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3000}`;

const PANES: { id: string; hash: string }[] = [
  { id: 'users', hash: '#users' },
  { id: 'audit', hash: '#audit' },
  { id: 'cost', hash: '#cost' },
];

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Table {
  cols: number;
  headers: string[];
}

/** The measurements both documents must agree on, per pane. */
interface Snapshot {
  pane: { box: Box | null; visibleChildren: number };
  ph: {
    pad: string;
    borderBottom: string;
    justify: string;
    h2: string;
    // description normalised to drop the live user count (data) and the
    // trailing "Maximum reached." so only the static word order is compared.
    d: string;
  };
  seats: {
    cols: string;
    gap: string;
    count: number;
    labels: string[];
  };
  mfaCard: { pad: string };
  budgetCard: { label: string; value: string };
  fcard: { present: boolean; pad: string; caption: string };
  h3s: string[];
  tables: Table[];
  hint: { text: string; display: string };
  lock: { present: boolean; text: string; size: string; color: string };
  fl: { inputCount: number };
  actions: { button: boolean; justify: string };
}

/**
 * Self-contained: runs inside both documents. `paneId` selects which settings
 * pane to measure. All helpers are defined inline so `page.evaluate` can
 * serialize the function.
 */
function collect(paneId: string): Snapshot {
  const q = (selector: string): Element | null => document.querySelector(selector);
  const all = (selector: string): Element[] => Array.from(document.querySelectorAll(selector));
  const within = (root: Element | null, selector: string): Element[] =>
    root ? Array.from(root.querySelectorAll(selector)) : [];
  const box = (el: Element | null): Box | null => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
  };
  const cs = (el: Element | null): CSSStyleDeclaration | null =>
    el ? getComputedStyle(el) : null;
  const pad = (el: Element | null): string => {
    const s = cs(el);
    return s ? `${s.paddingTop} ${s.paddingRight} ${s.paddingBottom} ${s.paddingLeft}` : 'missing';
  };

  const pane = q(`#${paneId}.pane`);
  const children = pane
    ? Array.from(pane.children).filter(
        (child) => getComputedStyle(child).display !== 'none',
      ).length
    : 0;

  const ph = q(`#${paneId} .ph`);
  const phStyle = cs(ph);
  const h2 = q(`#${paneId} .ph h2`);
  const d = q(`#${paneId} .ph .d`);
  const h2Style = cs(h2);

  const seats = q(`#${paneId} .seats`);
  const seatsStyle = cs(seats);
  const seatEls = all(`#${paneId} .seats .seat`);

  const mfaCard = q(`#${paneId} .pol`)?.closest('.card');
  const budgetCard = q(`#${paneId} .card`);
  const budgetLabel = budgetCard?.querySelector('b');
  const budgetValue = budgetCard?.querySelector('.num');

  const fcard = q(`#${paneId} .fcard`);
  const fcardCaption = fcard?.querySelector('figcaption, p');

  const h3s = within(q(`#${paneId}`), 'h3').map((h) => h.textContent?.trim() ?? '');

  const tables = within(q(`#${paneId}`), '.tw table').map((t) => {
    const headers = within(t, 'thead th');
    return { cols: headers.length, headers: headers.map((th) => th.textContent?.trim() ?? '') };
  });

  const hint = q(`#${paneId} p.hint`);
  const hintStyle = cs(hint);
  const hintRaw = hint?.textContent?.trim() ?? '';
  // Normalise the live gap/percent figures (data) out of the reconcile hint
  // so only the static copy is compared.
  const hintNorm = hintRaw
    .replace(/\d+(?:\.\d+)?% gap, /, '')
    .replace(/\d+(?:\.\d+)?/g, 'N');

  const lock = q(`#${paneId} .lock`);
  const lockStyle = cs(lock);

  const fl = q(`#${paneId} .fl`);
  const flInputs = fl ? within(fl, 'input, select') : [];
  const actions = q(`#${paneId} .actions`);
  const actionsStyle = cs(actions);
  const actionsButton = actions?.querySelector('button');

  const dRaw = d?.textContent?.trim() ?? '';
  // Normalise the live user count out of the description so only the static
  // word order is compared (prototype: "7 of 10 users", app: "4 of 10 users").
  const dNorm = dRaw.replace(/^\d+/, 'N').replace(/\s*Maximum reached\.\s*$/, '').trim();

  return {
    pane: { box: box(pane), visibleChildren: children },
    ph: {
      pad: pad(ph),
      borderBottom: phStyle
        ? `${phStyle.borderBottomWidth} ${phStyle.borderBottomStyle} ${phStyle.borderBottomColor}`
        : 'missing',
      justify: phStyle?.justifyContent ?? 'missing',
      h2: h2Style ? `${h2Style.fontSize} ${h2Style.lineHeight}` : 'missing',
      d: dNorm,
    },
    seats: {
      cols: seatsStyle?.gridTemplateColumns ?? 'missing',
      gap: seatsStyle ? `${seatsStyle.rowGap} ${seatsStyle.columnGap}` : 'missing',
      count: seatEls.length,
      labels: seatEls.map((s) => {
        // Seat tile: role-name text node(s) followed by a <b class="num">.
        // Collect only the role name (static), not the live count (data).
        return [...s.childNodes]
          .filter((n) => n.nodeType === Node.TEXT_NODE)
          .map((n) => n.textContent ?? '')
          .join('')
          .trim();
      }),
    },
    mfaCard: { pad: pad(mfaCard ?? null) },
    budgetCard: {
      label: budgetLabel?.textContent?.trim() ?? 'missing',
      // Normalise monetary amounts out so only the static "USD N of N" form is compared.
      value: budgetValue
        ? budgetValue.textContent?.trim().replace(/\d+(?:\.\d+)?/g, 'N') ?? 'missing'
        : 'missing',
    },
    fcard: {
      present: !!fcard,
      pad: pad(fcard),
      caption: fcardCaption?.textContent?.trim() ?? 'missing',
    },
    h3s,
    tables,
    hint: {
      text: hintNorm,
      display: hintStyle?.display ?? 'missing',
    },
    lock: {
      present: !!lock,
      text: lock?.textContent?.trim() ?? 'missing',
      size: lockStyle?.fontSize ?? 'missing',
      color: lockStyle?.color ?? 'missing',
    },
    fl: { inputCount: flInputs.length },
    actions: {
      button: !!actionsButton,
      justify: actionsStyle?.justifyContent ?? 'missing',
    },
  };
}

/** Reads the prototype's own pane at the current viewport, role forced to admin. */
async function readPrototype(page: Page, id: string, hash: string): Promise<Snapshot> {
  await page.addInitScript(() => {
    try {
      sessionStorage.setItem('fs_role', 'admin');
    } catch {
      /* file:// may block storage */
    }
  });
  await page.goto(`file://${path.join(PROTO_DIR, 'settings.html')}${hash}`);
  await expect(page.locator(`#${id}.pane`)).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(200);
  return page.evaluate(collect, id);
}

async function signIn(
  page: Page,
  email = 'sysadmin@testcompany.com',
  password = 'YourPassword123!', // pragma: allowlist secret
): Promise<void> {
  await page.context().clearCookies();
  await page.goto(`${BASE_URL}/sign-in`);
  await page.getByLabel('Work email').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

/** Hash-only navigation keeps already-running BFF requests alive. */
async function showSettingsPane(page: Page, hash: string): Promise<void> {
  await page.evaluate((nextHash) => {
    window.location.hash = nextHash;
  }, hash);
}

/** Registers a JSON route matched on the exact backend path, ignoring the query. */
function routePath(
  page: Page,
  pathname: string,
  handler: (route: import('@playwright/test').Route) => Promise<void>,
): ReturnType<Page['route']> {
  return page.route(
    (arg) => {
      const url = String(arg);
      return url.includes(pathname) && !url.includes(`${pathname}/`);
    },
    handler,
  );
}

function jsonBody(body: unknown, status = 200) {
  return { status, contentType: 'application/json', body: JSON.stringify(body) };
}

/** Registers a JSON route matched by URL substring. In Playwright 1.65 the
   route matcher argument stringifies to the request URL, so `String(arg)` is
   the reliable way to read it (route.request() is not exposed here). */
function routeByPath(page: Page, path: string, body: unknown): ReturnType<Page['route']> {
  return page.route(
    (arg) => {
      try { return String(arg).includes(path); } catch { return false; }
    },
    async (route) => {
      await route.fulfill(jsonBody(body));
    },
  );
}

const COST_PATHS = [
  '/api/backend/cost/summary',
  '/api/backend/cost/by-service',
  '/api/backend/cost/by-model',
  '/api/backend/cost/daily',
  '/api/backend/cost/budget',
] as const;

function utcMonth(offset = 0): string {
  const now = new Date();
  const date = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + offset, 1));
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`;
}

function costBody(path: string, month: string | null) {
  const selected = month ?? utcMonth();
  if (path.endsWith('/summary')) {
    return {
      contract_version: 1,
      month: selected,
      total_usd: '38.42',
      budget_usd: '50.00',
      budget_used_pct: 77,
      currency: 'USD',
      questions_answered: 4,
      documents_processed: 7,
      cost_per_question_usd: '0.480',
    };
  }
  if (path.endsWith('/by-service')) {
    return {
      contract_version: 1,
      month: selected,
      total_usd: '38.42',
      items: [
        { service: 'Model inference', usage: 12840, cost_usd: '22.10', share_pct: 57.6 },
        { service: 'Document reading', usage: 96, cost_usd: '9.60', share_pct: 25.0 },
        { service: 'Hosting', usage: 730, cost_usd: '6.72', share_pct: 17.5 },
      ],
    };
  }
  if (path.endsWith('/by-model')) {
    return {
      contract_version: 1,
      month: selected,
      total_usd: '38.42',
      items: [
        {
          model: 'gpt-4o',
          used_for: 'Reasoning, chart generation',
          calls: 8420,
          tokens_in: 12400000,
          tokens_out: 3100000,
          cost_usd: '15.80',
        },
      ],
    };
  }
  if (path.endsWith('/daily')) {
    return {
      contract_version: 1,
      month: selected,
      items: [
        { date: '2026-11-01', cost_usd: '1.42' },
        { date: '2026-11-02', cost_usd: '2.10' },
        { date: '2026-11-03', cost_usd: '1.85' },
        { date: '2026-11-04', cost_usd: '2.30' },
        { date: '2026-11-05', cost_usd: '1.95' },
      ],
    };
  }
  return {
    contract_version: 1,
    month: selected,
    monthly_budget_usd: '50.00',
    current_spend_usd: '38.42',
    remaining_usd: '11.58',
    percent_used: 77,
    is_over_budget: false,
    reconcile_tolerance_percent: 7,
    reconciliation: {
      estimated_total_usd: '38.42',
      provider_billed_usd: '40.00',
      gap_percent: 3.5,
      tolerance_percent: 7,
      within_tolerance: true,
    },
  };
}

/** Stubs the cost/users/audit HTTP boundary so the pane renders seeded data. */
async function stubPane(page: Page, id: string): Promise<void> {
  if (id === 'users') {
    await page.route('**/api/backend/users', (route) => {
      if (route.request().method() === 'GET') {
        void route.fulfill(
          jsonBody({
            contract_version: 1,
            items: [
              {
                user_id: 'u-1', email: 'alice@example.com', role: 'system_admin',
                role_name: 'System Admin', mfa_status: 'enabled', status: 'Active',
                last_active: '2026-11-25T09:00:00Z', is_current_user: true,
              },
              {
                user_id: 'u-2', email: 'bob@example.com', role: 'executive_leadership',
                role_name: 'Executive Leadership', mfa_status: 'enabled', status: 'Active',
                last_active: '2026-11-24T09:00:00Z', is_current_user: false,
              },
              {
                user_id: 'u-3', email: 'carol@example.com', role: 'corporate_finance_planners',
                role_name: 'Corporate Finance & Planners', mfa_status: 'required_not_setup',
                status: 'Active', last_active: '2026-11-23T09:00:00Z', is_current_user: false,
              },
              {
                user_id: 'u-4', email: 'dan@example.com', role: 'audit_compliance',
                role_name: 'Audit & Compliance', mfa_status: 'not_set_up', status: 'Invited',
                last_active: null, is_current_user: false,
              },
            ],
            seat_limit: 10,
            seat_usage: 4,
            role_limits: {
              executive_leadership: 3,
              corporate_finance_planners: 4,
              audit_compliance: 2,
              system_admin: 1,
            },
          }),
        );
        return;
      }
      void route.continue();
    });
  } else if (id === 'audit') {
    await page.route('**/api/backend/audit-logs', (route) => {
      if (route.request().method() === 'GET') {
        void route.fulfill(
          jsonBody({
            contract_version: 1,
            items: [
              {
                id: 'audit-1', actor_id: null, action: 'document.uploaded',
                resource_type: 'document', resource_id: 'doc-1', detail: {},
                actor_display_name: 'Ravi Menon',
                resource_display_text: 'Q3 Management Report',
                detail_display_text: 'Uploaded version 2 (48 pages)',
                created_at: '2026-10-12T09:00:00Z',
              },
              {
                id: 'audit-2', actor_id: null, action: 'document.uploaded',
                resource_type: 'document', resource_id: 'doc-2', detail: {},
                actor_display_name: 'Asha Kapoor',
                resource_display_text: 'Q3 Cost Breakdown',
                detail_display_text: 'Uploaded version 1 (21 pages)',
                created_at: '2026-10-10T09:00:00Z',
              },
              {
                id: 'audit-3', actor_id: null, action: 'user.invited',
                resource_type: 'user', resource_id: 'user-4', detail: {},
                actor_display_name: 'Meera Shah',
                resource_display_text: 'meera.shah@testcompany.com',
                detail_display_text: 'Invited as Audit & Compliance',
                created_at: '2026-10-08T09:00:00Z',
              },
              {
                id: 'audit-4', actor_id: null, action: 'dashboard.stale',
                resource_type: 'kpi', resource_id: 'revenue', detail: {},
                actor_display_name: 'System',
                resource_display_text: 'Revenue KPI',
                detail_display_text: 'Figure may change after document update',
                created_at: '2026-11-25T08:00:00Z',
              },
            ],
            next_cursor: null,
          }),
        );
        return;
      }
      void route.continue();
    });
  } else if (id === 'cost') {
    const month = utcMonth();
    for (const path of COST_PATHS) {
      void routeByPath(page, path, costBody(path, month));
    }
  }
}

/** Waits until the pane has hydrated from its endpoint. */
async function waitPaneReady(page: Page, id: string): Promise<void> {
  await expect(page.locator(`#${id}.pane.on`), `the ${id} pane is active`).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(200);
}

/** Reads the app's own pane at the current viewport. */
async function readApp(page: Page, id: string, hash: string): Promise<Snapshot> {
  await stubPane(page, id);
  await page.goto(`${BASE_URL}/settings${hash}`);
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await expect(page.locator(`#${id}.pane.on`)).toBeVisible();
  await waitPaneReady(page, id);
  return page.evaluate(collect, id);
}

/** Diffs two snapshots and returns one line per mismatch. */
function diff(proto: Snapshot, app: Snapshot): string[] {
  const mismatches: string[] = [];
  const walk = (prefix: string, p: unknown, a: unknown): void => {
    if (p === null || a === null || typeof p !== 'object' || typeof a !== 'object') {
      if (JSON.stringify(p) !== JSON.stringify(a)) {
        mismatches.push(`${prefix}: prototype=${JSON.stringify(p)} app=${JSON.stringify(a)}`);
      }
      return;
    }
    if (Array.isArray(p) || Array.isArray(a)) {
      if (JSON.stringify(p) !== JSON.stringify(a)) {
        mismatches.push(`${prefix}: prototype=${JSON.stringify(p)} app=${JSON.stringify(a)}`);
      }
      return;
    }
    for (const key of Object.keys(p as Record<string, unknown>)) {
      walk(
        `${prefix}.${key}`,
        (p as Record<string, unknown>)[key],
        (a as Record<string, unknown>)[key],
      );
    }
  };
  walk('snapshot', proto, app);
  return mismatches;
}

test.describe('Settings pane parity with prototype/settings.html', () => {
  for (const { id, hash } of PANES) {
    test(`${id} pane structure, styles and copy match the prototype`, async ({
      page,
    }) => {
      await signIn(page);
      const proto = await readPrototype(page, id, hash);
      const app = await readApp(page, id, hash);

      expect(app.pane.box, 'the app paints the pane').not.toBeNull();
      expect(app.pane.visibleChildren, 'the pane holds the prototype children').toBe(
        proto.pane.visibleChildren,
      );

      const mismatches = diff(proto, app).filter(
        // Intentional divergences from the binding prototype:
        // - pane.box.x / pane.box.y differ because the app renders inside the
        //   shared Shell (mobile pt-12 + fixed MobileHeader) while the
        //   prototype is a standalone page.
        // - ph.borderBottom is a 0-width border: browsers report "none" vs
        //   "solid" with no visible difference.
        // - seats.* for the Cost pane are excluded: the prototype's renderCost
        //   writes its tiles into the shadowed `<symbol id="ck">` (duplicate-id
        //   bug), so the visible prototype seats grid is empty while the app
        //   renders the four #407 tiles. Tile parity is intentionally skipped.
        (m) =>
          !m.startsWith('snapshot.pane.box.') &&
          !m.startsWith('snapshot.ph.borderBottom') &&
          !(id === 'cost' && m.startsWith('snapshot.seats.')),
      );
      expect(mismatches, mismatches.join('\n')).toEqual([]);
    });

    test(`${id} pane behaves like the prototype`, async ({ page }) => {
      await signIn(page);
      await stubPane(page, id);
      await page.goto(`${BASE_URL}/settings${hash}`);
      await waitPaneReady(page, id);

      // The `.ph` header row shows the pane title and description.
      await expect(page.locator(`#${id} .ph h2`)).toBeVisible();
      await expect(page.locator(`#${id} .ph .d`)).toBeVisible();

      // Users seat tiles show `count of limit` (prototype role grid).
      if (id === 'users') {
        const seats = page.locator('#users .seats .seat');
        await expect(seats).toHaveCount(4);
        for (const seat of await seats.all()) {
          const num = await seat.locator('b.num').textContent();
          expect(num).toMatch(/^\d+ of \d+$/);
        }
      }
    });
  }
});

/** An API row: the browser must read the display fields, not legacy aliases. */
function auditRow(overrides: Record<string, unknown> = {}) {
  return {
    id: `entry-${Math.random().toString(36).slice(2)}`,
    actor_id: null,
    action: 'document.uploaded',
    resource_type: 'document',
    resource_id: 'doc-1',
    detail: { version: 2 },
    actor_display_name: 'Priya Nair',
    resource_display_text: 'Q3 Management Report',
    detail_display_text: 'Uploaded version 2 (48 pages)',
    created_at: '2026-10-12T09:00:00Z',
    ...overrides,
  };
}

function auditPage(items: ReturnType<typeof auditRow>[], nextCursor: string | null = null) {
  return { contract_version: 1, items, next_cursor: nextCursor };
}

test.describe('Settings audit log API integration', () => {
  test('filters, display fields and cursor pages all come from the API', async ({ page }) => {
    const requests: URLSearchParams[] = [];
    await routePath(page, '/api/backend/audit-logs/actions', (route) =>
      route.fulfill(
        jsonBody({
          contract_version: 1,
          // Includes a value absent from the first page: options are company-wide.
          actions: ['document.uploaded', 'user.invited', 'user.role_changed'],
        }),
      ),
    );
    await routePath(page, '/api/backend/audit-logs', (route) => {
      const params = new URL(route.request().url()).searchParams;
      requests.push(params);
      if (params.get('query') === 'no match') {
        return route.fulfill(jsonBody(auditPage([], null)));
      }
      if (params.get('cursor') === 'cursor-1') {
        return route.fulfill(
          jsonBody(
            auditPage(
              [
                auditRow({
                  id: 'third',
                  action: 'user.invited',
                  actor_display_name: 'Asha Kapoor',
                  resource_display_text: 'meera.shah@testcompany.com',
                  detail_display_text: 'Invited as Audit & Compliance',
                  created_at: '2026-10-10T09:00:00Z',
                }),
                auditRow({
                  id: 'fourth',
                  action: 'user.role_changed',
                  actor_display_name: 'Ravi Menon',
                  resource_display_text: 'meera.shah@testcompany.com',
                  detail_display_text: 'Executive Leadership to Audit & Compliance',
                  created_at: '2026-10-08T09:00:00Z',
                }),
              ],
              null,
            ),
          ),
        );
      }
      return route.fulfill(
        jsonBody(
          auditPage(
            [
              auditRow({ id: 'first' }),
              auditRow({
                id: 'second',
                action: 'document.uploaded',
                actor_display_name: 'Meera Shah',
                resource_display_text: 'Q3 Cost Breakdown',
                detail_display_text: 'Uploaded version 1 (21 pages)',
                created_at: '2026-10-11T09:00:00Z',
              }),
            ],
            'cursor-1',
          ),
        ),
      );
    });

    await signIn(page);
    await page.goto(`${BASE_URL}/settings#audit`);
    await expect(page.locator('#audit.pane.on')).toBeVisible();
    const rows = page.locator('#audit .tw tbody tr');
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toContainText('Priya Nair');
    await expect(rows.first()).toContainText('Q3 Management Report');
    await expect(rows.first()).toContainText('Uploaded version 2 (48 pages)');
    await expect(rows.first()).toContainText('Oct 12, 2026');

    const actionOptions = page.locator('#audit-action option');
    await expect(actionOptions).toContainText(['document.uploaded', 'user.invited']);
    await expect(page.getByText('Read only. Entries can’t be edited or deleted.')).toBeVisible();

    await page.getByPlaceholder('Search actor, resource or detail').fill('Q3');
    await page.locator('#audit-action').selectOption('document.uploaded');
    await expect
      .poll(() => requests.some((r) => r.get('query') === 'Q3' && r.get('action') === 'document.uploaded'))
      .toBe(true);
    expect(
      requests.some(
        (r) =>
          r.get('query') === 'Q3' &&
          r.get('action') === 'document.uploaded' &&
          r.get('limit') === '8' &&
          r.get('cursor') === null,
      ),
      'a changed filter resets pagination',
    ).toBe(true);

    await page.getByRole('button', { name: 'Show more' }).click();
    await expect(rows).toHaveCount(4);
    expect(
      requests.some(
        (r) =>
          r.get('cursor') === 'cursor-1' &&
          r.get('query') === 'Q3' &&
          r.get('action') === 'document.uploaded',
      ),
      'Show more sends the next cursor with the active filters',
    ).toBe(true);

    await page.getByPlaceholder('Search actor, resource or detail').fill('no match');
    await expect(page.locator('#audit .tw tbody')).toContainText('No entries match.');
  });

  test('pane presence follows capabilities, not a role name in the component', async ({ page }) => {
    await signIn(page, 'auditor@testcompany.com', 'YourPassword123!'); // pragma: allowlist secret
    await page.goto(`${BASE_URL}/settings#audit`);
    await expect(page.locator('#audit.pane')).toHaveCount(1);
    await expect(page.locator('#users')).toHaveCount(0);
    await expect(page.locator('#cost')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Users', exact: true })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Cost view', exact: true })).toHaveCount(0);

    await signIn(page, 'manager@testcompany.com', 'YourPassword123!'); // pragma: allowlist secret
    await page.goto(`${BASE_URL}/settings#users`);
    await expect(page.locator('#users.pane')).toHaveCount(1);
    await expect(page.locator('#audit')).toHaveCount(0);
    await expect(page.locator('#cost')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Audit log', exact: true })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Cost view', exact: true })).toHaveCount(0);
  });
});

test.describe('Settings cost view API integration', () => {
  test('the two-month selector sends real YYYY-MM values to all five endpoints', async ({ page }) => {
    // Request interception only observes this seam: the responses come from the
    // running backend, so a prototype index or a missing month cannot be masked.
    const requests: { path: string; month: string | null }[] = [];
    page.on('request', (request) => {
      const url = new URL(request.url());
      const path = COST_PATHS.find((candidate) => url.pathname === candidate);
      if (path) requests.push({ path, month: url.searchParams.get('month') });
    });

    await signIn(page);
    await page.goto(`${BASE_URL}/settings#cost`);

    const select = page.locator('#cost-month');
    await expect(select.locator('option')).toHaveCount(2);
    expect(
      await select.locator('option').evaluateAll((options) =>
        options.map((option) => (option as HTMLOptionElement).value),
      ),
    ).toEqual([utcMonth(), utcMonth(-1)]);

    await expect
      .poll(() => requests.length)
      .toBeGreaterThanOrEqual(COST_PATHS.length);

    await select.selectOption(utcMonth(-1));
    await expect
      .poll(() => requests.filter((request) => request.month === utcMonth(-1)).length)
      .toBeGreaterThanOrEqual(COST_PATHS.length);

    for (const path of COST_PATHS) {
      const months = new Set(
        requests
          .filter((request) => request.path === path)
          .map((request) => request.month)
          .filter((month): month is string => month !== null),
      );
      expect([...months].sort(), `${path} receives both YYYY-MM values`).toEqual(
        [utcMonth(), utcMonth(-1)].sort(),
      );
    }
    expect(
      requests.every((request) => request.month !== null && /^\d{4}-\d{2}$/.test(request.month)),
      'no prototype month indices reach the API',
    ).toBe(true);
  });
});

type UserItem = {
  user_id: string;
  email: string;
  role: string;
  role_name: string;
  mfa_status: string;
  status: string;
  last_active: string | null;
  is_current_user: boolean;
};

function userItem(overrides: Partial<UserItem> = {}): UserItem {
  return {
    user_id: 'u-1',
    email: 'alice@example.com',
    role: 'system_admin',
    role_name: 'System Admin',
    mfa_status: 'enabled',
    status: 'active',
    last_active: '2026-11-25T09:00:00Z',
    is_current_user: true,
    ...overrides,
  };
}

function userList(items: UserItem[], overrides: Record<string, unknown> = {}) {
  return {
    contract_version: 1,
    items,
    seat_limit: 10,
    seat_usage: items.length,
    role_limits: {
      executive_leadership: 3,
      corporate_finance_planners: 4,
      audit_compliance: 2,
      system_admin: 1,
    },
    role_change_propagation_seconds: 60,
    ...overrides,
  };
}

function userResponse(item: UserItem) {
  return { contract_version: 1, ...item };
}

function deferred() {
  let release!: () => void;
  const promise = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { promise, release };
}

async function openRowMenu(page: Page, email: string): Promise<void> {
  const row = page.locator('#users tbody tr').filter({ hasText: email });
  await row.locator('button[aria-haspopup="menu"]').click();
  await expect(page.getByRole('menu')).toBeVisible();
}

test.describe('Settings users API integration', () => {
  test('invites through the API and renders the row only after the response', async ({ page }) => {
    let items = [
      userItem(),
      userItem({
        user_id: 'u-2',
        email: 'bob@example.com',
        role: 'executive_leadership',
        role_name: 'Executive Leadership',
        is_current_user: false,
      }),
      userItem({
        user_id: 'u-3',
        email: 'carol@example.com',
        role: 'audit_compliance',
        role_name: 'Audit & Compliance',
        mfa_status: 'not_set_up',
        status: 'invited',
        last_active: null,
        is_current_user: false,
      }),
    ];
    const posted: Record<string, unknown>[] = [];
    const inviteGate = deferred();
    await routePath(page, '/api/backend/users', async (route) => {
      if (route.request().method() === 'GET') {
        return route.fulfill(jsonBody(userList(items)));
      }
      if (route.request().method() === 'POST') {
        posted.push(route.request().postDataJSON() as Record<string, unknown>);
        await inviteGate.promise;
        const created = userItem({
          user_id: 'u-4',
          email: 'new.user@example.com',
          role: 'audit_compliance',
          role_name: 'Audit & Compliance',
          mfa_status: 'not_set_up',
          status: 'invited',
          last_active: null,
          is_current_user: false,
        });
        items = [...items, created];
        return route.fulfill(jsonBody(userResponse(created), 201));
      }
      return route.continue();
    });

    await signIn(page);
    await page.goto(`${BASE_URL}/settings#users`);
    await expect(page.locator('#users tbody tr')).toHaveCount(3, { timeout: 15_000 });
    await expect(page.locator('#users .ph .d')).toHaveText('3 of 10 users');
    const auditSeat = page.locator('#users .seats .seat').filter({ hasText: 'Audit & Compliance' });
    await expect(auditSeat).toContainText('1 of 2');

    await page.getByRole('button', { name: 'Invite user' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('textbox').fill('new.user@example.com');
    await dialog.getByRole('combobox').selectOption('audit_compliance');
    await dialog.getByRole('button', { name: 'Send invite' }).click();

    await expect.poll(() => posted.length).toBe(1);
    await expect(page.locator('#users tbody')).not.toContainText('new.user@example.com');
    inviteGate.release();
    await expect(page.locator('#users tbody')).toContainText('new.user@example.com');
    expect(posted[0]).toEqual({ email: 'new.user@example.com', role: 'audit_compliance' });
    await expect(page.locator('#users .saved.on[role="status"]')).toContainText(
      'Invite sent to new.user@example.com.',
    );
    await expect(page.locator('#users .ph .d')).toHaveText('4 of 10 users');
    await expect(auditSeat).toContainText('2 of 2');
  });

  test('limit failures show approved feedback and leave no phantom row', async ({ page }) => {
    const items = [userItem()];
    let attempts = 0;
    await routePath(page, '/api/backend/users', async (route) => {
      if (route.request().method() === 'GET') {
        return route.fulfill(jsonBody(userList(items)));
      }
      attempts += 1;
      const detail =
        attempts === 1
          ? 'Maximum seat limit of 10 reached. Cannot invite more users.'
          : 'Role limit of 2 for Audit & Compliance reached.';
      return route.fulfill(jsonBody({ detail }, 409));
    });

    await signIn(page);
    await page.goto(`${BASE_URL}/settings#users`);
    await expect(page.locator('#users tbody tr')).toHaveCount(1, { timeout: 15_000 });
    await page.getByRole('button', { name: 'Invite user' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('textbox').fill('seat.full@example.com');
    await dialog.getByRole('combobox').selectOption('audit_compliance');
    await dialog.getByRole('button', { name: 'Send invite' }).click();
    await expect(dialog.getByRole('alert')).toHaveText('Maximum reached.');

    await dialog.getByRole('textbox').fill('role.full@example.com');
    await dialog.getByRole('button', { name: 'Send invite' }).click();
    await expect(dialog.getByRole('alert')).toHaveText(
      'Audit & Compliance is full. Choose another role.',
    );
    expect(attempts).toBe(2);
    await expect(page.locator('#users tbody tr')).toHaveCount(1);
    await expect(page.locator('#users tbody')).toContainText('alice@example.com');
  });

  test('row menu actions call the API, refresh rows and show approved toasts', async ({
    page,
  }) => {
    const alice = userItem();
    const bob = userItem({
      user_id: 'u-2',
      email: 'bob@example.com',
      role: 'executive_leadership',
      role_name: 'Executive Leadership',
      is_current_user: false,
    });
    const carol = userItem({
      user_id: 'u-3',
      email: 'carol@example.com',
      role: 'audit_compliance',
      role_name: 'Audit & Compliance',
      mfa_status: 'not_set_up',
      status: 'invited',
      last_active: null,
      is_current_user: false,
    });
    let items = [alice, bob, carol];
    const changes: Record<string, unknown>[] = [];
    let resetCount = 0;
    let resendCount = 0;
    let deactivateCount = 0;

    await routePath(page, '/api/backend/users', (route) =>
      route.fulfill(jsonBody(userList(items, { role_change_propagation_seconds: 45 }))),
    );
    await routePath(page, '/api/backend/users/u-2', async (route) => {
      const method = route.request().method();
      if (method === 'PATCH') {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        changes.push(body);
        if (body.role) {
          items = items.map((item) =>
            item.user_id === 'u-2'
              ? { ...item, role: String(body.role), role_name: 'Corporate Finance & Planners' }
              : item,
          );
        }
        if (body.status) {
          items = items.map((item) =>
            item.user_id === 'u-2' ? { ...item, status: String(body.status) } : item,
          );
        }
        return route.fulfill(jsonBody(userResponse(items[1]!)));
      }
      deactivateCount += 1;
      items = items.map((item) =>
        item.user_id === 'u-2' ? { ...item, status: 'inactive' } : item,
      );
      return route.fulfill({ status: 204 });
    });
    await routePath(page, '/api/backend/users/u-2/reset-mfa', async (route) => {
      resetCount += 1;
      items = items.map((item) =>
        item.user_id === 'u-2' ? { ...item, mfa_status: 'required_not_setup' } : item,
      );
      return route.fulfill(
        jsonBody({
          contract_version: 1,
          message: 'MFA has been reset.',
          requires_setup_at_next_signin: true,
        }),
      );
    });
    await routePath(page, '/api/backend/users/u-3/resend-invite', async (route) => {
      resendCount += 1;
      return route.fulfill({ status: 204 });
    });

    await signIn(page);
    await page.goto(`${BASE_URL}/settings#users`);
    await expect(page.locator('#users tbody tr')).toHaveCount(3, { timeout: 15_000 });
    await expect(
      page.locator('#users p.hint').filter({ hasText: 'Role changes take effect' }),
    ).toHaveText('Role changes take effect within 45 seconds.');
    const toast = page.locator('#users .saved.on[role="status"]');
    const bobRow = page.locator('#users tbody tr').filter({ hasText: 'bob@example.com' });

    await openRowMenu(page, 'bob@example.com');
    await page.getByRole('menuitem', { name: 'Edit user' }).click();
    await page.getByRole('dialog').getByRole('combobox').selectOption('corporate_finance_planners');
    await page.getByRole('dialog').getByRole('button', { name: 'Save changes' }).click();
    await expect(toast).toContainText('Role updated. It takes effect within 45 seconds.');
    await expect(bobRow).toContainText('Corporate Finance & Planners');
    expect(changes[0]).toEqual({ role: 'corporate_finance_planners' });

    await openRowMenu(page, 'bob@example.com');
    await page.getByRole('menuitem', { name: 'Reset MFA' }).click();
    await expect(page.getByRole('dialog')).toContainText(
      'bob will set up multi-factor sign-in again at their next sign in.',
    );
    await page.getByRole('dialog').getByRole('button', { name: 'Reset MFA' }).click();
    await expect(toast).toContainText('MFA reset for bob.');
    await expect(bobRow).toContainText('Required, not set up');
    expect(resetCount).toBe(1);

    await openRowMenu(page, 'carol@example.com');
    await page.getByRole('menuitem', { name: 'Resend invite' }).click();
    await expect(toast).toContainText('Invitation resent to carol@example.com.');
    expect(resendCount).toBe(1);

    await openRowMenu(page, 'bob@example.com');
    await page.getByRole('menuitem', { name: 'Deactivate' }).click();
    await expect(page.getByRole('dialog')).toContainText(
      'bob will lose access within 45 seconds. Their past activity stays in the audit log.',
    );
    await page.getByRole('dialog').getByRole('button', { name: 'Deactivate' }).click();
    await expect(toast).toContainText('User deactivated.');
    await expect(bobRow).toContainText('Inactive');
    expect(deactivateCount).toBe(1);

    await openRowMenu(page, 'bob@example.com');
    await page.getByRole('menuitem', { name: 'Reactivate' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Reactivate' }).click();
    await expect(toast).toContainText('User reactivated.');
    await expect(bobRow).toContainText('Active');
    expect(changes[1]).toEqual({ status: 'active' });
  });

  test('row actions are unavailable while a request is in flight', async ({ page }) => {
    const items = [
      userItem(),
      userItem({
        user_id: 'u-3',
        email: 'carol@example.com',
        role: 'audit_compliance',
        role_name: 'Audit & Compliance',
        mfa_status: 'not_set_up',
        status: 'invited',
        last_active: null,
        is_current_user: false,
      }),
    ];
    const gate = deferred();
    await routePath(page, '/api/backend/users', (route) =>
      route.fulfill(jsonBody(userList(items))),
    );
    await routePath(page, '/api/backend/users/u-3/resend-invite', async (route) => {
      await gate.promise;
      return route.fulfill({ status: 204 });
    });

    await signIn(page);
    await page.goto(`${BASE_URL}/settings#users`);
    await expect(page.locator('#users tbody tr')).toHaveCount(2, { timeout: 15_000 });
    await openRowMenu(page, 'carol@example.com');
    await page.getByRole('menuitem', { name: 'Resend invite' }).click();
    const menuItems = page.getByRole('menuitem');
    expect(await menuItems.count()).toBeGreaterThan(0);
    for (const item of await menuItems.all()) {
      await expect(item).toBeDisabled();
    }
    await expect(page.getByRole('button', { name: 'Invite user' })).toBeDisabled();
    gate.release();
    await expect(page.locator('#users .saved.on[role="status"]')).toContainText(
      'Invitation resent to carol@example.com.',
    );
  });
});

/**
 * Live-path guard for #410. No route fulfils a Settings API response; the one
 * `page.route` handler below calls `route.continue()` only to delay a real POST
 * while proving the Users row is not optimistic. Every response is fulfilled by
 * the BFF/backend. The browser-side development seed must never be allowed to
 * answer, and a missing backend is a failure rather than a reason to fall back.
 */
interface ObservedResponse {
  url: string;
  method: string;
  status: number;
  body: Promise<unknown>;
}

const LIVE_API_PREFIXES = [
  '/api/backend/users',
  '/api/backend/audit-logs',
  '/api/backend/cost/',
] as const;

function isLiveApiUrl(url: string): boolean {
  const pathname = new URL(url).pathname;
  return LIVE_API_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

/**
 * The sysadmin dev identity is browser-only and has no backend user record, so
 * it cannot write the profile records that generate audit rows. Seed those rows
 * through the normal browser sign-in helper with the seeded admin dev identity;
 * the guard still drives the three panes as sysadmin and observes only real
 * backend responses.
 */
async function seedAuditFixtureRows(page: Page): Promise<void> {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!'); // pragma: allowlist secret
  const stamp = Date.now();
  for (let index = 0; index < 10; index += 1) {
    const response = await page.request.patch(`${BASE_URL}/api/backend/profile`, {
      data: { name: `Live Guard Audit ${stamp}-${index}` },
    });
    expect(response.ok(), `audit fixture row ${index} must be written`).toBe(true);
  }
}

function observeLiveBackend(page: Page) {
  const responses: ObservedResponse[] = [];
  const failures: string[] = [];
  page.on('response', (response) => {
    if (!isLiveApiUrl(response.url())) return;
    responses.push({
      url: response.url(),
      method: response.request().method(),
      status: response.status(),
      body: response.json().catch(() => null) as Promise<unknown>,
    });
  });
  page.on('requestfailed', (request) => {
    if (isLiveApiUrl(request.url())) failures.push(`${request.method()} ${request.url()}`);
  });
  return { responses, failures };
}

function assertLiveBackend(
  observed: ReturnType<typeof observeLiveBackend>,
  expectation: string,
): void {
  expect(observed.failures, `${expectation}: no Settings API request may fail`).toEqual([]);
  expect(observed.responses.length, `${expectation}: the backend must answer`).toBeGreaterThan(0);
  const failed = observed.responses
    .filter((response) => response.status < 200 || response.status >= 300)
    .map(
      (response) =>
        `${response.method} ${new URL(response.url).pathname} -> ${response.status}`,
    );
  expect(failed, `${expectation}: no Settings API response may be an error`).toEqual([]);
}

async function liveJson(
  observed: ReturnType<typeof observeLiveBackend>,
  method: string,
  pathname: string,
  match: (url: URL) => boolean = () => true,
  last = false,
): Promise<unknown> {
  const matches = observed.responses.filter((response) => {
    const url = new URL(response.url);
    return response.method === method && url.pathname === pathname && match(url);
  });
  const selected = last ? matches.at(-1) : matches[0];
  return selected ? await selected.body : null;
}

function sawLiveGet(
  observed: ReturnType<typeof observeLiveBackend>,
  pathname: string,
  match: (url: URL) => boolean = () => true,
): boolean {
  return observed.responses.some((response) => {
    const url = new URL(response.url);
    return response.method === 'GET' && url.pathname === pathname && match(url);
  });
}

function liveGetCount(
  observed: ReturnType<typeof observeLiveBackend>,
  pathname: string,
): number {
  return observed.responses.filter(
    (response) => response.method === 'GET' && new URL(response.url).pathname === pathname,
  ).length;
}

async function liveCostBodies(
  observed: ReturnType<typeof observeLiveBackend>,
  month: string,
): Promise<{ summary: Record<string, unknown>; budget: Record<string, unknown> }> {
  const summary = await liveJson(
    observed,
    'GET',
    '/api/backend/cost/summary',
    (url) => url.searchParams.get('month') === month,
  );
  const budget = await liveJson(
    observed,
    'GET',
    '/api/backend/cost/budget',
    (url) => url.searchParams.get('month') === month,
  );
  expect(summary, `cost summary for ${month} must come from the backend`).not.toBeNull();
  expect(budget, `cost budget for ${month} must come from the backend`).not.toBeNull();
  return {
    summary: summary as Record<string, unknown>,
    budget: budget as Record<string, unknown>,
  };
}

async function expectCostTilesFromApi(page: Page, summary: Record<string, unknown>): Promise<void> {
  const tiles = page.locator('#cost .seats .seat');
  const countFormat = new Intl.NumberFormat('en-US');
  await expect(tiles).toHaveCount(4);
  await expect(tiles.nth(0)).toContainText(`USD ${String(summary.total_usd)}`);
  await expect(tiles.nth(1)).toContainText(
    countFormat.format(Number(summary.questions_answered)),
  );
  await expect(tiles.nth(2)).toContainText(
    countFormat.format(Number(summary.documents_processed)),
  );
  const costPerQuestion = summary.cost_per_question_usd;
  await expect(tiles.nth(3)).toContainText(
    costPerQuestion ? `USD ${String(costPerQuestion)}` : '—',
  );
}

/** Uses only backend list data so a previously filled role cannot break the guard. */
function availableRole(list: {
  items: { role: string }[];
  role_limits: Record<string, number>;
}): string {
  const counts = new Map<string, number>();
  for (const item of list.items) {
    counts.set(item.role, (counts.get(item.role) ?? 0) + 1);
  }
  const role = Object.entries(list.role_limits).find(
    ([name, limit]) => (counts.get(name) ?? 0) < limit,
  )?.[0];
  expect(role, 'a role with a free seat must come from the backend').toBeTruthy();
  return role!;
}

async function expectReconciliationFromApi(
  page: Page,
  budget: Record<string, unknown>,
): Promise<void> {
  const reconciliation = budget.reconciliation as Record<string, unknown> | null | undefined;
  const statusTolerance = reconciliation?.tolerance_percent as number | null | undefined;
  const tolerance =
    statusTolerance ?? (budget.reconcile_tolerance_percent as number | null | undefined);
  const note = page.locator('#cost #crc');
  const toleranceCopy = tolerance === null || tolerance === undefined ? '' : `${tolerance}% limit`;

  expect(reconciliation, 'a provider bill must be seeded for the guard months').not.toBeNull();
  expect(reconciliation!.provider_billed_usd, 'the API must report a billed total').not.toBeNull();
  expect(reconciliation!.gap_percent, 'the API must report a measured gap').not.toBeNull();

  if (
    !reconciliation ||
    reconciliation.provider_billed_usd === null ||
    reconciliation.gap_percent === null
  ) {
    await expect(note).toContainText('No provider bill is available for this month.');
  } else {
    await expect(note).toContainText(`${String(reconciliation.gap_percent)}% gap`);
    await expect(note).toContainText(
      reconciliation.within_tolerance ? 'within the' : 'above the',
    );
  }
  if (toleranceCopy) await expect(note).toContainText(toleranceCopy);
}

test.describe('Settings live API guard', () => {
  test('drives Users, Audit log and Cost view through the real BFF', async ({ page }) => {
    await seedAuditFixtureRows(page);
    const observed = observeLiveBackend(page);

    // Cost view: every request carries a real month, and every drawn figure is
    // copied from the observed API body rather than the development seed.
    await signIn(page);
    await showSettingsPane(page, '#cost');
    await expect(page.locator('#cost.pane.on')).toBeVisible();
    await expect(page.locator('#cost .seats .seat')).toHaveCount(4);

    const select = page.locator('#cost-month');
    const currentMonth = utcMonth();
    const previousMonth = utcMonth(-1);
    const months = [currentMonth, previousMonth];
    const costGets = () =>
      observed.responses.filter((response) => {
        const url = new URL(response.url);
        return (
          response.method === 'GET' && (COST_PATHS as readonly string[]).includes(url.pathname)
        );
      });
    const assertEveryCostGetHasRealMonth = (): void => {
      const requests = costGets();
      expect(
        requests.length,
        'all five cost endpoints must be called for both months',
      ).toBeGreaterThanOrEqual(COST_PATHS.length * 2);
      for (const path of COST_PATHS) {
        const monthsForPath = requests
          .filter((response) => new URL(response.url).pathname === path)
          .map((response) => new URL(response.url).searchParams.get('month'));
        expect([...new Set(monthsForPath)].sort(), `${path} receives both YYYY-MM values`).toEqual(
          [currentMonth, previousMonth].sort(),
        );
      }
    };

    await expect
      .poll(() =>
        COST_PATHS.every((path) =>
          sawLiveGet(observed, path, (url) => url.searchParams.get('month') === currentMonth),
        ),
      )
      .toBe(true);

    for (const month of months) {
      if (month !== currentMonth) {
        await select.selectOption(month);
        await expect
          .poll(() =>
            COST_PATHS.every((path) =>
              sawLiveGet(observed, path, (url) => url.searchParams.get('month') === month),
            ),
          )
          .toBe(true);
      }
      const { summary, budget } = await liveCostBodies(observed, month);
      await expectCostTilesFromApi(page, summary);
      await expectReconciliationFromApi(page, budget);
    }
    assertEveryCostGetHasRealMonth();
    assertLiveBackend(observed, 'Cost view');

    // Audit log: the live page is bounded, Show more sends the API cursor, and
    // a changed filter is sent to the backend rather than applied in-browser.
    await showSettingsPane(page, '#audit');
    await expect(page.locator('#audit.pane.on')).toBeVisible();
    const rows = page.locator('#audit .tw tbody tr');
    await expect(rows).toHaveCount(8);
    const firstPage = (await liveJson(
      observed,
      'GET',
      '/api/backend/audit-logs',
      (url) => url.searchParams.get('limit') === '8' && url.searchParams.get('cursor') === null,
    )) as { items: Record<string, unknown>[]; next_cursor: string | null } | null;
    expect(firstPage, 'audit page must come from the backend').not.toBeNull();
    expect(firstPage?.next_cursor, 'seeded audit fixtures must exercise pagination').toBeTruthy();

    const firstItem = firstPage!.items[0]!;
    const firstRow = rows.first();
    const cells = firstRow.locator('td');
    await expect(cells.nth(0)).toContainText(String(firstItem.actor_display_name));
    await expect(cells.nth(2)).toContainText(String(firstItem.resource_display_text));
    await expect(cells.nth(3)).toContainText(String(firstItem.detail_display_text));
    const createdAt = new Date(String(firstItem.created_at));
    expect(Number.isNaN(createdAt.getTime()), 'the API timestamp must be valid').toBe(false);
    const timestampCell = cells.nth(4);
    await expect(timestampCell).toContainText(String(createdAt.getUTCDate()));
    await expect(timestampCell).toContainText(
      new Intl.DateTimeFormat('en-US', { month: 'short', timeZone: 'UTC' }).format(createdAt),
    );
    await expect(timestampCell).toContainText(String(createdAt.getUTCFullYear()));

    await page.getByRole('button', { name: 'Show more' }).click();
    await expect
      .poll(() =>
        sawLiveGet(
          observed,
          '/api/backend/audit-logs',
          (url) => url.searchParams.get('cursor') === firstPage!.next_cursor,
        ),
      )
      .toBe(true);
    await expect.poll(() => rows.count()).toBeGreaterThan(8);

    // Derive the filter from an observed API row instead of a seed-like
    // constant: the backend must answer for a value it actually returned.
    const filterQuery = String(firstItem.actor_display_name);
    expect(filterQuery, 'the API row must supply a searchable actor').toBeTruthy();
    await page.getByPlaceholder('Search actor, resource or detail').fill(filterQuery);
    await expect
      .poll(() =>
        sawLiveGet(
          observed,
          '/api/backend/audit-logs',
          (url) => url.searchParams.get('query') === filterQuery,
        ),
      )
      .toBe(true);
    const filtered = (await liveJson(
      observed,
      'GET',
      '/api/backend/audit-logs',
      (url) => url.searchParams.get('query') === filterQuery,
      true,
    )) as { items: Record<string, unknown>[] } | null;
    expect(filtered, 'filtered audit rows must come from the backend').not.toBeNull();
    await expect(rows).toHaveCount(filtered!.items.length);
    if (filtered!.items.length > 0) {
      await expect(rows.first()).toContainText(
        String(filtered!.items[0]!.detail_display_text),
      );
    }
    assertLiveBackend(observed, 'Audit log');

    // Users: the row is rendered only after a successful create response, and
    // a row action changes the stored user rather than browser state alone.
    await showSettingsPane(page, '#users');
    await expect(page.locator('#users.pane.on')).toBeVisible();
    const list = (await liveJson(observed, 'GET', '/api/backend/users')) as {
      items: { email: string; role: string }[];
      role_limits: Record<string, number>;
    } | null;
    expect(list, 'users list must come from the backend').not.toBeNull();
    expect(list!.items.length).toBeGreaterThan(0);
    const renderedEmails = await page.locator('#users tbody tr td.u span').allTextContents();
    expect(renderedEmails.sort(), 'the users table must render exactly the backend rows').toEqual(
      list!.items.map((item) => item.email).sort(),
    );

    const email = `live-guard-${Date.now()}@example.com`;
    const invitedRow = page.locator('#users tbody tr').filter({ hasText: email });
    await page.getByRole('button', { name: 'Invite user' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('textbox').fill(email);
    await dialog.getByRole('combobox').selectOption(availableRole(list!));

    // Delay the POST without fulfilling it: the response still comes from the
    // backend, and the row must stay absent while that response is pending.
    let createResponseReceived = false;
    const createResponse = page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        new URL(response.url()).pathname === '/api/backend/users' &&
        response.status() === 201,
    );
    void createResponse.then(
      () => {
        createResponseReceived = true;
      },
      () => {
        createResponseReceived = true;
      },
    );
    const createRequest = page.waitForRequest((request) => {
      if (
        request.method() !== 'POST' ||
        new URL(request.url()).pathname !== '/api/backend/users'
      ) {
        return false;
      }
      const body = request.postDataJSON() as { email?: unknown } | null;
      return body?.email === email;
    });
    await page.route('**/api/backend/users', async (route) => {
      if (route.request().method() === 'POST') {
        await new Promise((resolve) => setTimeout(resolve, 250));
      }
      await route.continue();
    });
    await dialog.getByRole('button', { name: 'Send invite' }).click();
    await createRequest;
    expect(createResponseReceived, 'the POST must still be pending').toBe(false);
    await expect(invitedRow, 'the invited row must not be optimistic').toHaveCount(0);
    await createResponse;
    await page.unroute('**/api/backend/users');
    await expect(invitedRow).toHaveCount(1);

    const created = (await liveJson(observed, 'POST', '/api/backend/users')) as {
      user_id: string;
    } | null;
    expect(created?.user_id, 'the created user id must come from the backend').toBeTruthy();

    const usersGetCountBeforeAction = liveGetCount(observed, '/api/backend/users');
    await invitedRow.locator('button[aria-haspopup="menu"]').click();
    await page.getByRole('menuitem', { name: 'Deactivate' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Deactivate' }).click();
    await expect(invitedRow).toContainText('Inactive');
    await expect
      .poll(() => liveGetCount(observed, '/api/backend/users'))
      .toBeGreaterThan(usersGetCountBeforeAction);
    const refreshed = (await liveJson(observed, 'GET', '/api/backend/users', () => true, true)) as {
      items: { user_id: string; status: string }[];
    };
    expect(
      refreshed.items.find((item) => item.user_id === created!.user_id)?.status,
      'the row action must change stored state',
    ).toBe('inactive');
    assertLiveBackend(observed, 'Users');

    // Per-role absence stays with the live guard so permission drift fails in
    // the same run as the pane data drift.
    await signIn(page, 'auditor@testcompany.com', 'YourPassword123!'); // pragma: allowlist secret
    await page.goto(`${BASE_URL}/settings`);
    await expect(page.locator('#audit.pane')).toHaveCount(1);
    await expect(page.locator('#users')).toHaveCount(0);
    await expect(page.locator('#cost')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Users', exact: true })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Cost view', exact: true })).toHaveCount(0);

    await signIn(page, 'manager@testcompany.com', 'YourPassword123!'); // pragma: allowlist secret
    await page.goto(`${BASE_URL}/settings`);
    await expect(page.locator('#users.pane')).toHaveCount(1);
    await expect(page.locator('#audit')).toHaveCount(0);
    await expect(page.locator('#cost')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Audit log', exact: true })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Cost view', exact: true })).toHaveCount(0);
  });
});
