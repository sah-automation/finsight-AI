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
import { expect, test, type Locator, type Page } from '@playwright/test';

const PROTO_DIR = path.join(__dirname, '..', '..', 'prototype');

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

/** One control of the pane's `.fl` filter row: box model plus type metrics.
    `offsetTop` is relative to the row (the app renders inside the shared
    Shell, so an absolute y would differ by the mobile header offset). */
interface ControlLook {
  offsetTop: string;
  height: string;
  maxWidth: string;
  fontSize: string;
  /** The control spans the whole filter row (prototype at 900px and down). */
  fullWidth: boolean;
}

/** How one table cell paints its value. */
interface CellLook {
  background: string;
  fontSize: string;
  lineHeight: string;
  fontWeight: string;
  color: string;
  textAlign: string;
  whiteSpace: string;
  padding: string;
}

/** The mono action chip in the Action column. */
interface ActLook {
  present: boolean;
  fontFamily: string;
  fontSize: string;
  fontWeight: string;
  background: string;
  padding: string;
  borderRadius: string;
  whiteSpace: string;
}

/** How one seat tile paints its "N of M" value. */
interface SeatValue {
  align: string;
  weight: string;
  size: string;
  line: string;
  display: string;
}

/** The MFA policy card: title weight, row/column direction and the switch. */
interface MfaCard {
  pad: string;
  titleWeight: string;
  direction: string;
  swChecked: string;
  swSize: string;
}

/** Phone-card collapse of a 4+ column table (UI_STANDARDS §11 ResponsiveTable). */
interface PhoneCards {
  table: string;
  tbody: string;
  thead: string;
  row: string;
  cell: string;
  /** `data-l` labels on the body cells after the title cell, empty when the
      table is not collapsed to cards at this width. */
  labels: string[];
}

/** MFA column presentation: every cell a badge, and the distinct badge tones. */
interface MfaColumn {
  allBadges: boolean;
  tones: string[];
}

/** The "You" badge on the current user's row. */
interface YouBadge {
  present: boolean;
  bg: string;
  color: string;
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
    values: SeatValue[];
  };
  mfaCard: MfaCard;
  phoneCards: PhoneCards;
  mfaColumn: MfaColumn;
  youBadge: YouBadge;
  budgetCard: { label: string; value: string };
  fcard: { present: boolean; pad: string; caption: string };
  h3s: string[];
  tables: Table[];
  hint: { text: string; display: string };
  lock: { present: boolean; text: string; size: string; color: string };
  fl: {
    inputCount: number;
    display: string;
    gap: string;
    flexWrap: string;
    /** The unfiltered option copy ("All actions", not "Action"). */
    firstOption: string;
    placeholder: string;
    controls: ControlLook[];
    /** Both controls share one row, side by side (prototype at desktop). */
    inline: boolean;
    /** Every control spans the row (prototype at 900px and down). */
    stackedFullWidth: boolean;
  };
  actions: { button: boolean; justify: string };
  /** Audit pane only: the table's cells, the action chip, the timestamp shape
      and the Show more button. `null` on the other panes so their diffs stay
      about their own content. */
  headerCells: CellLook[] | null;
  cells: CellLook[] | null;
  act: ActLook | null;
  /** `12 Oct 2026, 09:00` — date and time, as the prototype prints it. */
  timestampShaped: boolean | null;
  showMore: { present: boolean; height: string; fontSize: string } | null;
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
  const pol = q(`#${paneId} .pol`);
  const polStyle = cs(pol);
  const polTitle = cs(pol?.querySelector('b') ?? null);
  const sw = pol?.querySelector('.sw') ?? null;
  const swRect = sw?.getBoundingClientRect();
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

  /* ---- Phone cards, MFA column and the You badge (users pane) ---- */
  const paneTable = q(`#${paneId} .tw table`);
  const headCells = paneTable ? within(paneTable, 'thead th') : [];
  const bodyRows = paneTable ? within(paneTable, 'tbody tr') : [];
  const mfaIndex = headCells.findIndex((th) => th.textContent?.trim() === 'MFA');
  const mfaCells =
    mfaIndex >= 0
      ? bodyRows.map((row) => row.children[mfaIndex]).filter((cell): cell is Element => !!cell)
      : [];
  const mfaBadges = mfaCells
    .map((cell) => cell.querySelector('.badge'))
    .filter((badge): badge is Element => !!badge);
  const tones = [
    ...new Set(
      mfaBadges.map((badge) => {
        const style = cs(badge);
        return style ? `${style.backgroundColor}|${style.color}` : 'missing';
      }),
    ),
  ].sort();

  const firstRow = bodyRows[0] ?? null;
  const phoneCards: PhoneCards = {
    table: cs(paneTable)?.display ?? 'missing',
    tbody: cs(paneTable?.querySelector('tbody') ?? null)?.display ?? 'missing',
    thead: cs(paneTable?.querySelector('thead') ?? null)?.display ?? 'missing',
    row: cs(firstRow)?.display ?? 'missing',
    cell: cs(firstRow?.children[0] ?? null)?.display ?? 'missing',
    labels: firstRow
      ? Array.from(firstRow.children)
          .slice(1)
          .map((cell) => cell.getAttribute('data-l') ?? '')
      : [],
  };

  const youEl = q(`#${paneId} td.u .badge`);
  const youStyle = cs(youEl);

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
  const flStyle = cs(fl);
  const flRect = fl?.getBoundingClientRect() ?? null;
  const flInputs = fl ? within(fl, 'input, select') : [];
  const controls: ControlLook[] = flInputs.map((el) => {
    const r = el.getBoundingClientRect();
    const s = cs(el);
    return {
      // Relative to the row: the app renders inside the shared Shell, so an
      // absolute y would differ by the mobile header offset.
      offsetTop: flRect ? String(Math.round(r.top - flRect.top)) : 'missing',
      height: String(Math.round(r.height)),
      maxWidth: s?.maxWidth ?? 'missing',
      fontSize: s?.fontSize ?? 'missing',
      fullWidth: flRect ? r.width >= flRect.width - 1 : false,
    };
  });
  const offsetTops = controls.map((control) => control.offsetTop);
  const flSelect = fl?.querySelector('select') ?? null;
  const flInput = fl?.querySelector('input') ?? null;

  const actions = q(`#${paneId} .actions`);
  const actionsStyle = cs(actions);
  const actionsButton = actions?.querySelector('button');

  /* ---- Audit table: cell paint, action chip, timestamp shape, Show more ----
     Scoped to the audit pane so the other panes' diffs stay about their own
     content: their tables have different columns and no `.act` chip. */
  const auditTable = paneId === 'audit' ? paneTable : null;
  const auditRow = auditTable ? within(auditTable, 'tbody tr')[0] ?? null : null;
  const cellLook = (el: Element | null): CellLook | null => {
    const s = cs(el);
    if (!el || !s) return null;
    return {
      background: s.backgroundColor,
      fontSize: s.fontSize,
      lineHeight: s.lineHeight,
      fontWeight: s.fontWeight,
      color: s.color,
      textAlign: s.textAlign,
      whiteSpace: s.whiteSpace,
      padding: pad(el),
    };
  };
  const cellLooks = (els: Element[]): CellLook[] =>
    els.map((el) => cellLook(el)).filter((look): look is CellLook => look !== null);
  const headerCells = auditTable ? cellLooks(within(auditTable, 'thead th')) : null;
  const cells = auditRow ? cellLooks(Array.from(auditRow.children)) : null;
  const actEl = auditRow?.querySelector('.act') ?? null;
  const actStyle = cs(actEl);
  const act: ActLook =
    actEl && actStyle
      ? {
          present: true,
          // The two documents declare the same stack with different comma
          // spacing, so compare the families, not the punctuation.
          fontFamily: (actStyle.fontFamily || '')
            .split(',')
            .map((family) => family.trim().toLowerCase())
            .join(','),
          fontSize: actStyle.fontSize,
          fontWeight: actStyle.fontWeight,
          background: actStyle.backgroundColor,
          padding: pad(actEl),
          borderRadius: actStyle.borderTopLeftRadius,
          whiteSpace: actStyle.whiteSpace,
        }
      : {
          present: false,
          fontFamily: 'missing',
          fontSize: 'missing',
          fontWeight: 'missing',
          background: 'missing',
          padding: 'missing',
          borderRadius: 'missing',
          whiteSpace: 'missing',
        };
  const timestampText = auditRow?.children[4]?.textContent?.trim() ?? '';
  const showMoreButton = actionsButton ?? null;
  const showMoreStyle = cs(showMoreButton);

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
      values: seatEls.map((s) => {
        const style = cs(s.querySelector('b'));
        return style
          ? {
              align: style.textAlign,
              weight: style.fontWeight,
              size: style.fontSize,
              line: style.lineHeight,
              display: style.display,
            }
          : { align: 'missing', weight: 'missing', size: 'missing', line: 'missing', display: 'missing' };
      }),
    },
    mfaCard: {
      pad: pad(mfaCard ?? null),
      titleWeight: polTitle?.fontWeight ?? 'missing',
      direction: polStyle?.flexDirection ?? 'missing',
      swChecked: sw?.getAttribute('aria-checked') ?? 'missing',
      swSize: swRect ? `${Math.round(swRect.width)}x${Math.round(swRect.height)}` : 'missing',
    },
    phoneCards,
    mfaColumn: {
      allBadges: mfaCells.length > 0 && mfaBadges.length === mfaCells.length,
      tones,
    },
    youBadge: {
      present: !!youEl,
      bg: youStyle?.backgroundColor ?? 'missing',
      color: youStyle?.color ?? 'missing',
    },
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
    fl: {
      inputCount: flInputs.length,
      display: flStyle?.display ?? 'missing',
      gap: flStyle?.gap ?? 'missing',
      flexWrap: flStyle?.flexWrap ?? 'missing',
      // The unfiltered option copy ("All actions", not "Action").
      firstOption: flSelect?.querySelector('option')?.textContent?.trim() ?? 'missing',
      placeholder: flInput?.getAttribute('placeholder') ?? 'missing',
      controls,
      // Both controls share one row, side by side (prototype at desktop).
      inline: controls.length > 1 && offsetTops.every((top) => top === offsetTops[0]),
      // Every control spans the row (prototype at 900px and down).
      stackedFullWidth: controls.length > 0 && controls.every((c) => c.fullWidth),
    },
    actions: {
      button: !!actionsButton,
      justify: actionsStyle?.justifyContent ?? 'missing',
    },
    headerCells,
    cells,
    act,
    // `12 Oct 2026, 09:00` — date and time, as the prototype prints it.
    timestampShaped: auditRow
      ? /^\d{1,2} [A-Za-z]{3} \d{4}, \d{2}:\d{2}$/.test(timestampText)
      : null,
    showMore: paneId === 'audit' && showMoreButton
      ? {
          // The prototype hides the button once every row fits on screen.
          present: !showMoreButton.classList.contains('hidden'),
          height: String(Math.round(showMoreButton.getBoundingClientRect().height)),
          fontSize: showMoreStyle?.fontSize ?? 'missing',
        }
      : null,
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
  email = 'companyadmin@testcompany.com',
  password = 'YourPassword123!', // pragma: allowlist secret
): Promise<void> {
  await page.context().clearCookies();
  await page.goto('/sign-in');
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
                user_id: 'u-1', email: 'alice@example.com', role: 'company_admin',
                role_name: 'Company Admin', mfa_status: 'enabled', status: 'Active',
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
              company_admin: 1,
            },
          }),
        );
        return;
      }
      void route.continue();
    });
  } else if (id === 'audit') {
    // routePath, not a glob: the pane requests `/audit-logs?limit=8`, and a
    // Playwright glob anchors the whole URL, so `**/audit-logs` never matches
    // a query string and the rows only appear if the live backend answers
    // inside waitPaneReady's 200 ms.
    await routePath(page, '/api/backend/audit-logs', async (route) => {
      if (route.request().method() === 'GET') {
        await route.fulfill(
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
      await route.continue();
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
  await page.goto(`/settings${hash}`);
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await expect(page.locator(`#${id}.pane.on`)).toBeVisible();
  await waitPaneReady(page, id);
  return page.evaluate(collect, id);
}

/** Diffs two snapshots and returns one line per mismatch. */
function diff<T>(proto: T, app: T): string[] {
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

/* ==========================================================================
   Settings navigation — prototype `route()` in settings.html marks BOTH the
   sidebar group (`.subs a`) and the sticky tab strip (`#sub a`) from
   `location.hash`, so the selected sub-page carries `aria-current` and paints
   `--bg-subtle`. The app renders the same two lists in different containers
   (the sidebar `<ul>` has no `.subs` class), so anchors are keyed by their
   hash target instead of by a shared ancestor selector.
   ========================================================================== */

interface NavLinkLook {
  current: boolean;
  background: string;
  color: string;
  weight: string;
}

interface NavLook {
  /** Keyed `sidebar:Profile`, `tabs:Profile`, … */
  links: Record<string, NavLinkLook>;
  /** The Settings group button, which the prototype marks too (`.gb[aria-current]`). */
  group: NavLinkLook | null;
}

/** Self-contained: runs inside both documents (see `collect`). */
function collectNav(): NavLook {
  // Inlined: `page.evaluate` serialises this function's source, so it cannot
  // close over the module scope.
  const paneIds = ['profile', 'notifications', 'users', 'audit', 'cost'];
  const links: Record<string, NavLinkLook> = {};
  const anchors = Array.from(document.querySelectorAll('a[href*="#"]'));
  for (const anchor of anchors) {
    const href = anchor.getAttribute('href') ?? '';
    const hash = href.slice(href.indexOf('#') + 1);
    if (!paneIds.includes(hash)) continue;
    const style = getComputedStyle(anchor);
    const kind = anchor.closest('.sub') ? 'tabs' : 'sidebar';
    links[`${kind}:${anchor.textContent?.trim() ?? ''}`] = {
      current: anchor.hasAttribute('aria-current'),
      background: style.backgroundColor,
      color: style.color,
      weight: style.fontWeight,
    };
  }
  // Prototype `.gb[aria-current]` recolours the group button; font size is
  // excluded because it is a UA default in one document and `text-sm` in the
  // other, unrelated to the selected state.
  const group = document.querySelector('nav button[aria-label="Settings"]');
  const groupStyle = group ? getComputedStyle(group) : null;
  return {
    links,
    group: group && groupStyle
      ? {
          current: group.hasAttribute('aria-current'),
          background: groupStyle.backgroundColor,
          color: groupStyle.color,
          weight: groupStyle.fontWeight,
        }
      : null,
  };
}

/** Reads the prototype's navigation with the `id` pane selected. */
async function readPrototypeNav(page: Page, id: string): Promise<NavLook> {
  await page.addInitScript(() => {
    try {
      sessionStorage.setItem('fs_role', 'admin');
    } catch {
      /* file:// may block storage */
    }
  });
  await page.goto(`file://${path.join(PROTO_DIR, 'settings.html')}#${id}`);
  await expect(page.locator(`#${id}.pane`)).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(200);
  return page.evaluate(collectNav);
}

/** Reads the app's navigation with the `id` pane selected. */
async function readAppNav(page: Page, id: string): Promise<NavLook> {
  await stubPane(page, id);
  await page.goto(`/settings#${id}`);
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await waitPaneReady(page, id);
  return page.evaluate(collectNav);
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
      await page.goto(`/settings${hash}`);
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

test.describe('Settings navigation parity with prototype/settings.html', () => {
  for (const id of ['profile', 'users', 'audit']) {
    test(`the sidebar group and the tab strip mark ${id} selected like the prototype`, async ({
      page,
    }) => {
      await signIn(page);
      const proto = await readPrototypeNav(page, id);
      const app = await readAppNav(page, id);

      expect(Object.keys(proto.links), 'both lists carry every section').toEqual(
        Object.keys(app.links),
      );
      const mismatches = diff(proto, app);
      expect(mismatches, mismatches.join('\n')).toEqual([]);
    });
  }
});

/* ==========================================================================
   Row menu (the three-dot popup) — prototype `menu()` in settings.html.
   The prototype paints ONE body-level `position: fixed` popup, 4px under the
   trigger and anchored `left: max(8, trigger.right - 190)`, so the table's
   `overflow: auto` can never clip it. This reads the same popup from both
   documents, once per table row, and folds the readings into one shape — the
   row counts differ because permanent Delete is an accepted deviation.
   ========================================================================== */

interface MenuLook {
  present: boolean;
  position: string;
  minWidth: string;
  radius: string;
  pad: string;
  shadow: string;
  itemPad: string;
  itemRadius: string;
  itemWeight: string;
  /** Sorted unique per-row counts of disabled items, read from the popup
      itself (prototype paints it body-level): Reset MFA is disabled until the
      account has MFA on (prototype `menu()`), so a document that disables
      nothing or disables everything disagrees with the prototype. */
  disabledCounts: number[];
  /** Every row's popup sits exactly 4px under its trigger, left = max(8, right-190). */
  placedAtTrigger: boolean;
  /** True when an overflow ancestor (or the viewport) cuts the popup off. */
  clipped: boolean;
}

/** Self-contained: runs inside both documents (see `collect`). */
async function collectMenu(): Promise<MenuLook> {
  const styleOf = (el: Element | null): CSSStyleDeclaration | null =>
    el ? getComputedStyle(el) : null;
  const tick = () => new Promise<void>((resolve) => setTimeout(resolve, 30));

  const rows = Array.from(document.querySelectorAll('#users tbody tr'));
  const disabledCounts = new Set<number>();
  let present = false;
  let menuLook: MenuLook | null = null;
  let placedAtTrigger = true;
  let clipped = false;

  for (const row of rows) {
    const trigger = row.querySelector<HTMLElement>('[aria-haspopup="menu"]');
    if (!trigger) continue;
    trigger.click();
    await tick();

    const open = document.querySelector('[role="menu"]');
    if (!open) continue;
    present = true;

    // Clipping is read once, with the first popup: every later row would only
    // compare sample data, because the viewport test depends on the row count
    // and the pane's y offset — and both differ by design (the app renders
    // inside the Shell, and permanent Delete is an accepted deviation).
    const firstPopup = menuLook === null;
    if (!menuLook) {
      const menuStyle = styleOf(open);
      const itemStyle = styleOf(open.querySelector('[role="menuitem"]'));
      menuLook = {
        present: true,
        position: menuStyle?.position ?? 'missing',
        minWidth: menuStyle?.minWidth ?? 'missing',
        radius: menuStyle?.borderRadius ?? 'missing',
        pad: menuStyle
          ? `${menuStyle.paddingTop} ${menuStyle.paddingRight} ${menuStyle.paddingBottom} ${menuStyle.paddingLeft}`
          : 'missing',
        shadow: menuStyle?.boxShadow ?? 'missing',
        itemPad: itemStyle
          ? `${itemStyle.paddingTop} ${itemStyle.paddingRight} ${itemStyle.paddingBottom} ${itemStyle.paddingLeft}`
          : 'missing',
        itemRadius: itemStyle?.borderRadius ?? 'missing',
        itemWeight: itemStyle?.fontWeight ?? 'missing',
        disabledCounts: [],
        placedAtTrigger: true,
        clipped: false,
      };
    }

    const menuRect = open.getBoundingClientRect();
    const triggerRect = trigger.getBoundingClientRect();
    const openStyle = styleOf(open);
    disabledCounts.add(open.querySelectorAll('[role="menuitem"][disabled]').length);

    // Placement is only enforced where the prototype's own rule (4px under
    // the trigger) keeps the popup on-screen: the prototype never
    // repositions, so its lower-row popups fall below the fold and are
    // unreachable — the app flips those instead of reproducing the defect,
    // and skipping those rows keeps the comparison about design, not about
    // which rows happen to fit the viewport.
    const placementFits =
      triggerRect.bottom + 4 + menuRect.height <= window.innerHeight;
    if (
      placementFits &&
      (Math.round(menuRect.top - triggerRect.bottom) !== 4 ||
        Math.round(menuRect.left) !==
          Math.max(8, Math.round(triggerRect.right) - 190))
    ) {
      placedAtTrigger = false;
    }

    if (firstPopup && openStyle?.position === 'fixed') {
      if (
        menuRect.left < 0 ||
        menuRect.top < 0 ||
        menuRect.right > window.innerWidth ||
        menuRect.bottom > window.innerHeight
      ) {
        clipped = true;
      }
    } else if (firstPopup) {
      let ancestor = open.parentElement;
      while (ancestor) {
        const ancestorStyle = styleOf(ancestor);
        if (
          ancestorStyle &&
          (ancestorStyle.overflowX !== 'visible' || ancestorStyle.overflowY !== 'visible')
        ) {
          const ancestorRect = ancestor.getBoundingClientRect();
          if (
            menuRect.bottom > ancestorRect.bottom + 0.5 ||
            menuRect.top < ancestorRect.top - 0.5 ||
            menuRect.right > ancestorRect.right + 0.5 ||
            menuRect.left < ancestorRect.left - 0.5
          ) {
            clipped = true;
          }
        }
        ancestor = ancestor.parentElement;
      }
    }
  }

  return {
    present: menuLook ? present : false,
    position: menuLook?.position ?? 'missing',
    minWidth: menuLook?.minWidth ?? 'missing',
    radius: menuLook?.radius ?? 'missing',
    pad: menuLook?.pad ?? 'missing',
    shadow: menuLook?.shadow ?? 'missing',
    itemPad: menuLook?.itemPad ?? 'missing',
    itemRadius: menuLook?.itemRadius ?? 'missing',
    itemWeight: menuLook?.itemWeight ?? 'missing',
    disabledCounts: [...disabledCounts].sort((a, b) => a - b),
    placedAtTrigger,
    clipped,
  };
}

test.describe('Settings users row menu parity', () => {
  test('the three-dot popup matches the prototype design, placement and clipping', async ({
    page,
  }) => {
    await page.addInitScript(() => {
      try {
        sessionStorage.setItem('fs_role', 'admin');
      } catch {
        /* file:// may block storage */
      }
    });
    await page.goto(`file://${path.join(PROTO_DIR, 'settings.html')}#users`);
    await expect(page.locator('#users.pane')).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(200);
    const proto = await page.evaluate(collectMenu);

    // The stub must register before sign-in: sign-in lands on /settings and
    // the pane fetches during hydration, so a route registered afterwards
    // loses that race and the pane falls back to dev-mock rows.
    await stubPane(page, 'users');
    await signIn(page);
    await page.goto('/settings#users');
    await waitPaneReady(page, 'users');
    const app = await page.evaluate(collectMenu);

    const mismatches = diff(proto, app);
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('the popup closes on an outside click and on Escape', async ({ page }) => {
    // The stub must register before sign-in: sign-in lands on /settings and
    // the pane fetches during hydration, so a route registered afterwards
    // loses that race and the pane falls back to dev-mock rows.
    await stubPane(page, 'users');
    await signIn(page);
    await page.goto('/settings#users');
    await waitPaneReady(page, 'users');

    await openRowMenu(page, 'alice@example.com');
    await expect(page.getByRole('menu')).toBeVisible();
    await page.locator('#users .ph h2').click();
    await expect(page.getByRole('menu')).toHaveCount(0);

    await openRowMenu(page, 'alice@example.com');
    await expect(page.getByRole('menu')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByRole('menu')).toHaveCount(0);
  });

  test('Reset MFA is disabled until the account has MFA on', async ({ page }) => {
    // The stub must register before sign-in: sign-in lands on /settings and
    // the pane fetches during hydration, so a route registered afterwards
    // loses that race and the pane falls back to dev-mock rows.
    await stubPane(page, 'users');
    await signIn(page);
    await page.goto('/settings#users');
    await waitPaneReady(page, 'users');

    // carol@example.com is `required_not_setup` in the stub.
    const row = page.locator('#users tbody tr').filter({ hasText: 'carol@example.com' });
    await row.locator('button[aria-haspopup="menu"]').click();
    await expect(page.getByRole('menuitem', { name: 'Reset MFA' })).toBeDisabled();

    // bob@example.com is `enabled` in the stub.
    const enabled = page.locator('#users tbody tr').filter({ hasText: 'bob@example.com' });
    await enabled.locator('button[aria-haspopup="menu"]').click();
    await expect(page.getByRole('menuitem', { name: 'Reset MFA' })).toBeEnabled();
  });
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
    await page.goto('/settings#audit');
    await expect(page.locator('#audit.pane.on')).toBeVisible();
    const rows = page.locator('#audit .tw tbody tr');
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toContainText('Priya Nair');
    await expect(rows.first()).toContainText('Q3 Management Report');
    await expect(rows.first()).toContainText('Uploaded version 2 (48 pages)');
    await expect(rows.first()).toContainText('12 Oct 2026, 09:00');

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
    await page.goto('/settings#audit');
    await expect(page.locator('#audit.pane')).toHaveCount(1);
    await expect(page.locator('#users')).toHaveCount(0);
    await expect(page.locator('#cost')).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Users', exact: true })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Cost view', exact: true })).toHaveCount(0);

    await signIn(page, 'manager@testcompany.com', 'YourPassword123!'); // pragma: allowlist secret
    await page.goto('/settings#users');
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
    await page.goto('/settings#cost');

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
    role: 'company_admin',
    role_name: 'Company Admin',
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
      company_admin: 1,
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
    await page.goto('/settings#users');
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
    await page.goto('/settings#users');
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
    let permanentDeleteCount = 0;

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
    await routePath(page, '/api/backend/users/u-2/permanent', async (route) => {
      permanentDeleteCount += 1;
      items = items.filter((item) => item.user_id !== 'u-2');
      return route.fulfill({ status: 204 });
    });

    await signIn(page);
    await page.goto('/settings#users');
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

    // Permanent deletion is only offered once a row is inactive.
    await openRowMenu(page, 'bob@example.com');
    await expect(page.getByRole('menuitem', { name: 'Delete user' })).toHaveCount(0);
    await page.getByRole('menuitem', { name: 'Deactivate' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Deactivate' }).click();
    await expect(bobRow).toContainText('Inactive');

    await openRowMenu(page, 'bob@example.com');
    await page.getByRole('menuitem', { name: 'Delete user' }).click();
    await expect(page.getByRole('dialog')).toContainText(
      'This permanently removes bob. Their past activity stays in the audit log.',
    );
    await page.getByRole('dialog').getByRole('button', { name: 'Delete user' }).click();
    await expect(toast).toContainText('User deleted.');
    await expect(page.locator('#users tbody tr')).toHaveCount(2);
    expect(permanentDeleteCount).toBe(1);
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
    await page.goto('/settings#users');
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
 * the BFF/backend. Audit and billing fixtures are seeded by test bootstrap; the
 * browser-side development seed must never answer, and a missing backend is a
 * failure rather than a reason to fall back.
 */
interface ObservedResponse {
  url: string;
  method: string;
  status: number;
  body: Promise<unknown>;
}

type ObservedLiveBackend = ReturnType<typeof observeLiveBackend>;

const LIVE_API_PREFIXES = [
  '/api/backend/users',
  '/api/backend/audit-logs',
  '/api/backend/cost/',
] as const;
const AUDIT_PATH = '/api/backend/audit-logs';
const USERS_PATH = '/api/backend/users';

function isLiveApiUrl(url: string): boolean {
  const pathname = new URL(url).pathname;
  return LIVE_API_PREFIXES.some((prefix) => pathname.startsWith(prefix));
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

function assertLiveBackend(observed: ObservedLiveBackend, expectation: string): void {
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

function matchingResponses(
  observed: ObservedLiveBackend,
  method: string,
  pathname: string,
  match: (url: URL) => boolean = () => true,
): ObservedResponse[] {
  return observed.responses.filter((response) => {
    const url = new URL(response.url);
    return response.method === method && url.pathname === pathname && match(url);
  });
}

async function liveJson(
  observed: ObservedLiveBackend,
  method: string,
  pathname: string,
  match: (url: URL) => boolean = () => true,
  last = false,
): Promise<unknown> {
  const matches = matchingResponses(observed, method, pathname, match);
  const selected = last ? matches.at(-1) : matches[0];
  return selected ? await selected.body : null;
}

function sawLiveGet(
  observed: ObservedLiveBackend,
  pathname: string,
  match: (url: URL) => boolean = () => true,
): boolean {
  return matchingResponses(observed, 'GET', pathname, match).length > 0;
}

function liveGetCount(observed: ObservedLiveBackend, pathname: string): number {
  return matchingResponses(observed, 'GET', pathname).length;
}

async function liveCostBodies(
  observed: ObservedLiveBackend,
  month: string,
): Promise<{ summary: Record<string, unknown>; budget: Record<string, unknown> }> {
  const hasMonth = (url: URL) => url.searchParams.get('month') === month;
  const summary = await liveJson(observed, 'GET', '/api/backend/cost/summary', hasMonth);
  const budget = await liveJson(observed, 'GET', '/api/backend/cost/budget', hasMonth);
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
  await expect(tiles.nth(3)).toContainText(
    summary.cost_per_question_usd ? `USD ${String(summary.cost_per_question_usd)}` : '—',
  );
}

function assertEveryCostGetHasRealMonth(observed: ObservedLiveBackend, months: string[]): void {
  const requests = observed.responses.filter(
    (response) =>
      response.method === 'GET' &&
      (COST_PATHS as readonly string[]).includes(new URL(response.url).pathname),
  );
  expect(
    requests.length,
    'all five cost endpoints must be called for both months',
  ).toBeGreaterThanOrEqual(COST_PATHS.length * 2);
  for (const path of COST_PATHS) {
    const seen = requests
      .filter((response) => new URL(response.url).pathname === path)
      .map((response) => new URL(response.url).searchParams.get('month'));
    expect([...new Set(seen)].sort(), `${path} receives both YYYY-MM values`).toEqual(
      [...months].sort(),
    );
  }
}

async function waitForCostMonth(observed: ObservedLiveBackend, month: string): Promise<void> {
  await expect
    .poll(() =>
      COST_PATHS.every((path) =>
        sawLiveGet(observed, path, (url) => url.searchParams.get('month') === month),
      ),
    )
    .toBe(true);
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

  expect(reconciliation, 'a provider bill must be seeded for the guard months').not.toBeNull();
  expect(reconciliation!.provider_billed_usd, 'the API must report a billed total').not.toBeNull();
  expect(reconciliation!.gap_percent, 'the API must report a measured gap').not.toBeNull();
  expect(tolerance, 'the API must report a reconciliation tolerance').toBeGreaterThan(0);

  await expect(note).toContainText(`${String(reconciliation!.gap_percent)}% gap`);
  await expect(note).toContainText(reconciliation!.within_tolerance ? 'within the' : 'above the');
  await expect(note).toContainText(`${String(tolerance)}% limit`);
}

async function guardCostPane(page: Page, observed: ObservedLiveBackend): Promise<void> {
  await signIn(page);
  await showSettingsPane(page, '#cost');
  await expect(page.locator('#cost.pane.on')).toBeVisible();
  const months = [utcMonth(), utcMonth(-1)];
  await waitForCostMonth(observed, months[0]!);
  for (const month of months) {
    if (month !== months[0]) {
      await page.locator('#cost-month').selectOption(month);
      await waitForCostMonth(observed, month);
    }
    const { summary, budget } = await liveCostBodies(observed, month);
    await expectCostTilesFromApi(page, summary);
    await expectReconciliationFromApi(page, budget);
  }
  assertEveryCostGetHasRealMonth(observed, months);
  assertLiveBackend(observed, 'Cost view');
}

type AuditPageBody = { items: Record<string, unknown>[]; next_cursor: string | null };

async function firstAuditPage(observed: ObservedLiveBackend): Promise<AuditPageBody> {
  const result = (await liveJson(
    observed,
    'GET',
    AUDIT_PATH,
    (url) => url.searchParams.get('limit') === '8' && url.searchParams.get('cursor') === null,
  )) as AuditPageBody | null;
  expect(result, 'audit page must come from the backend').not.toBeNull();
  expect(result!.next_cursor, 'seeded audit fixtures must exercise pagination').toBeTruthy();
  return result!;
}

async function expectAuditRowFromApi(
  page: Page,
  firstItem: Record<string, unknown>,
): Promise<void> {
  const cells = page.locator('#audit .tw tbody tr').first().locator('td');
  await expect(cells.nth(0)).toContainText(String(firstItem.actor_display_name));
  await expect(cells.nth(2)).toContainText(String(firstItem.resource_display_text));
  await expect(cells.nth(3)).toContainText(String(firstItem.detail_display_text));
  const createdAt = new Date(String(firstItem.created_at));
  expect(Number.isNaN(createdAt.getTime()), 'the API timestamp must be valid').toBe(false);
  await expect(cells.nth(4)).toContainText(String(createdAt.getUTCDate()));
  await expect(cells.nth(4)).toContainText(
    new Intl.DateTimeFormat('en-US', { month: 'short', timeZone: 'UTC' }).format(createdAt),
  );
  await expect(cells.nth(4)).toContainText(String(createdAt.getUTCFullYear()));
}

async function waitForAuditGet(
  observed: ObservedLiveBackend,
  match: (url: URL) => boolean,
): Promise<void> {
  await expect.poll(() => sawLiveGet(observed, AUDIT_PATH, match)).toBe(true);
}

async function guardAuditFilters(
  page: Page,
  observed: ObservedLiveBackend,
  firstItem: Record<string, unknown>,
): Promise<void> {
  const rows = page.locator('#audit .tw tbody tr');
  const filterQuery = String(firstItem.actor_display_name);
  expect(filterQuery, 'the API row must supply a searchable actor').toBeTruthy();
  await page.getByPlaceholder('Search actor, resource or detail').fill(filterQuery);
  await waitForAuditGet(observed, (url) => url.searchParams.get('query') === filterQuery);
  const filtered = (await liveJson(
    observed,
    'GET',
    AUDIT_PATH,
    (url) => url.searchParams.get('query') === filterQuery,
    true,
  )) as { items: Record<string, unknown>[] } | null;
  expect(filtered, 'filtered audit rows must come from the backend').not.toBeNull();
  await expect(rows).toHaveCount(filtered!.items.length);
  if (filtered!.items.length > 0) {
    await expect(rows.first()).toContainText(String(filtered!.items[0]!.detail_display_text));
  }

  const actionFromApi = String(firstItem.action);
  expect(actionFromApi, 'the API row must supply a filterable action').toBeTruthy();
  await page.getByPlaceholder('Search actor, resource or detail').fill('');
  await page.locator('#audit-action').selectOption(actionFromApi);
  await waitForAuditGet(observed, (url) => url.searchParams.get('action') === actionFromApi);
}

async function guardAuditPane(page: Page, observed: ObservedLiveBackend): Promise<void> {
  await showSettingsPane(page, '#audit');
  await expect(page.locator('#audit.pane.on')).toBeVisible();
  const rows = page.locator('#audit .tw tbody tr');
  await expect(rows).toHaveCount(8);
  const firstPage = await firstAuditPage(observed);
  const firstItem = firstPage.items[0]!;
  await expectAuditRowFromApi(page, firstItem);
  await page.getByRole('button', { name: 'Show more' }).click();
  await waitForAuditGet(observed, (url) => url.searchParams.get('cursor') === firstPage.next_cursor);
  await expect.poll(() => rows.count()).toBeGreaterThan(8);
  await guardAuditFilters(page, observed, firstItem);
  assertLiveBackend(observed, 'Audit log');
}

type UsersList = {
  items: { email: string; role: string }[];
  role_limits: Record<string, number>;
};

async function expectUsersListFromApi(
  page: Page,
  observed: ObservedLiveBackend,
): Promise<UsersList> {
  const list = (await liveJson(observed, 'GET', USERS_PATH)) as UsersList | null;
  expect(list, 'users list must come from the backend').not.toBeNull();
  expect(list!.items.length).toBeGreaterThan(0);
  const renderedEmails = await page.locator('#users tbody tr td.u span').allTextContents();
  expect(renderedEmails.sort(), 'the users table must render exactly the backend rows').toEqual(
    list!.items.map((item) => item.email).sort(),
  );
  return list!;
}

async function delayCreateResponse(page: Page, email: string) {
  let received = false;
  const response = page.waitForResponse(
    (candidate) =>
      candidate.request().method() === 'POST' &&
      new URL(candidate.url()).pathname === USERS_PATH &&
      candidate.status() === 201,
  );
  void response.then(
    () => {
      received = true;
    },
    () => {
      received = true;
    },
  );
  const request = page.waitForRequest((candidate) => {
    if (candidate.method() !== 'POST' || new URL(candidate.url()).pathname !== USERS_PATH) {
      return false;
    }
    return (candidate.postDataJSON() as { email?: unknown } | null)?.email === email;
  });
  await page.route('**/api/backend/users', async (route) => {
    if (route.request().method() === 'POST') {
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    await route.continue();
  });
  return { response, request, isReceived: () => received };
}

async function guardUsersCreate(
  page: Page,
  observed: ObservedLiveBackend,
  list: UsersList,
): Promise<{ email: string; userId: string }> {
  const email = `live-guard-${Date.now()}@example.com`;
  const invitedRow = page.locator('#users tbody tr').filter({ hasText: email });
  await page.getByRole('button', { name: 'Invite user' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('textbox').fill(email);
  await dialog.getByRole('combobox').selectOption(availableRole(list));
  const pending = await delayCreateResponse(page, email);
  await dialog.getByRole('button', { name: 'Send invite' }).click();
  await pending.request;
  expect(pending.isReceived(), 'the POST must still be pending').toBe(false);
  await expect(invitedRow, 'the invited row must not be optimistic').toHaveCount(0);
  await pending.response;
  await page.unroute('**/api/backend/users');
  await expect(invitedRow).toHaveCount(1);
  const created = (await liveJson(observed, 'POST', USERS_PATH)) as { user_id: string } | null;
  expect(created?.user_id, 'the created user id must come from the backend').toBeTruthy();
  return { email, userId: created!.user_id };
}

async function guardUsersRowAction(
  page: Page,
  observed: ObservedLiveBackend,
  invitedRow: Locator,
  userId: string,
): Promise<void> {
  const before = liveGetCount(observed, USERS_PATH);
  await invitedRow.locator('button[aria-haspopup="menu"]').click();
  await page.getByRole('menuitem', { name: 'Deactivate' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Deactivate' }).click();
  await expect(invitedRow).toContainText('Inactive');
  await expect.poll(() => liveGetCount(observed, USERS_PATH)).toBeGreaterThan(before);
  const refreshed = (await liveJson(observed, 'GET', USERS_PATH, () => true, true)) as {
    items: { user_id: string; status: string }[];
  };
  expect(
    refreshed.items.find((item) => item.user_id === userId)?.status,
    'the row action must change stored state',
  ).toBe('inactive');
}

async function guardUsersPane(page: Page, observed: ObservedLiveBackend): Promise<void> {
  await showSettingsPane(page, '#users');
  await expect(page.locator('#users.pane.on')).toBeVisible();
  const list = await expectUsersListFromApi(page, observed);
  const created = await guardUsersCreate(page, observed, list);
  const invitedRow = page.locator('#users tbody tr').filter({ hasText: created.email });
  await guardUsersRowAction(page, observed, invitedRow, created.userId);
  assertLiveBackend(observed, 'Users');
}

interface RolePaneExpectation {
  email: string;
  visiblePane: string;
  hiddenPanes: string[];
  hiddenLinks: string[];
}

async function expectRolePanes(page: Page, expectation: RolePaneExpectation): Promise<void> {
  await signIn(page, expectation.email, 'YourPassword123!'); // pragma: allowlist secret
  await page.goto('/settings');
  await expect(page.locator(`${expectation.visiblePane}.pane`)).toHaveCount(1);
  for (const pane of expectation.hiddenPanes) {
    await expect(page.locator(pane)).toHaveCount(0);
  }
  for (const link of expectation.hiddenLinks) {
    await expect(page.getByRole('link', { name: link, exact: true })).toHaveCount(0);
  }
}

async function guardRoleAbsence(page: Page): Promise<void> {
  await expectRolePanes(page, {
    email: 'auditor@testcompany.com',
    visiblePane: '#audit',
    hiddenPanes: ['#users', '#cost'],
    hiddenLinks: ['Users', 'Cost view'],
  });
  await expectRolePanes(page, {
    email: 'manager@testcompany.com',
    visiblePane: '#users',
    hiddenPanes: ['#audit', '#cost'],
    hiddenLinks: ['Audit log', 'Cost view'],
  });
}

test.describe('Settings live API guard', () => {
  test('drives Users, Audit log and Cost view through the real BFF', async ({ page }) => {
    const observed = observeLiveBackend(page);
    await guardCostPane(page, observed);
    await guardAuditPane(page, observed);
    await guardUsersPane(page, observed);
    await guardRoleAbsence(page);
  });
});
