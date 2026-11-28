/**
 * Notifications pane parity — `web/src/app/(app)/settings/pane-notifications.tsx`
 * vs `prototype/settings.html#notifications`.
 *
 * The prototype is the binding visual source (phase2_spec §5, UI_STANDARDS §8.2,
 * ADR-0014). This spec is the feedback loop for the Notifications pane: it loads
 * the prototype HTML and the running app at the same viewport, reads the
 * computed styles and boxes of the same elements from both, and diffs them — so
 * it goes red when the card's table, the `.nh` header, the `Saved` indicator or
 * the switches drift from the prototype at any width.
 *
 * Approved differences (ADR-0014 + the decisions recorded on #390), each
 * asserted explicitly rather than silently filtered:
 *   - Email-only table: the Push column is not restored.
 *   - API-driven events: no "Mentions" row; the app's rows are the four
 *     configured event types, all of which exist in the prototype.
 *   - The push permission hint is omitted (it names a channel the pane does
 *     not show).
 *
 * Runs against the dev server on port 3210 (same harness as snapshots).
 */

import path from 'node:path';
import { expect, test, type Page } from '@playwright/test';

const PROTO_DIR = path.join(__dirname, '..', '..', 'prototype');
// Must be `localhost`, not `127.0.0.1`: only `localhost` hydrates (see
// playwright.config.ts).
const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3210}`;

const PUSH_HINT = 'Push notifications also need permission in your browser.';

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface SwitchSnap {
  present: boolean;
  checked: boolean;
  /** `x` is nulled by the approved-difference strip: without the Push column
   *  the Email column legitimately sits one column further right. */
  box: { x: number | null; y: number; w: number; h: number } | null;
  /** Offset of the switch centre from its cell centre, in px. */
  centerOffsetX: number | null;
  bg: string;
  radius: string;
  knob: { w: string; h: string; left: string; bg: string; transform: string };
  label: string | null;
}

interface RowSnap {
  label: string;
  desc: string;
  labelWeight: string;
  descSize: string;
  descColor: string;
  /** `td.ev` padding — independent of text wrap, so compared at every width. */
  pad: string;
  /** Line counts, diagnostic only: used to gate the height comparison. */
  labelLines?: number;
  descLines?: number;
  height: number | null;
  email: SwitchSnap;
}

/** The measurements both documents must agree on. */
interface Snapshot {
  card: { pad: string; gap: string; radius: string; border: string; bg: string; box: Box | null };
  nh: { display: string; justify: string; gap: string; box: Box | null } | 'missing';
  saved: {
    present: boolean;
    inHeader: boolean;
    text: string;
    opacity: string;
    size: string;
    color: string;
    w: number | null;
    h: number | null;
    /** saved top − header top: 0 when the indicator sits flush with the header. */
    topOffset: number | null;
    /** header right − saved right: 0 when the indicator is flush right. */
    rightOffset: number | null;
  };
  table: {
    fillsWrapper: boolean;
    borderCollapse: string;
    /** x/y/w only: the table height is covered by the per-row comparison,
     *  and the app legitimately has one fewer row than the prototype. */
    box: Pick<Box, 'x' | 'y' | 'w'> | null;
    wrapperBox: Pick<Box, 'x' | 'y' | 'w'> | null;
  };
  columns: string[];
  rowsByLabel: Record<string, RowSnap>;
  hint: string | null;
}

/**
 * Runs inside both documents. Selectors are the class names the prototype and
 * the app share; only the card class differs (`.card` vs `.settings-card`).
 */
function collect(): Snapshot {
  const q = (selector: string, root: ParentNode = document): Element | null =>
    root.querySelector(selector);
  const box = (el: Element | null): Box | null => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {
      x: Math.round(r.x),
      y: Math.round(r.y),
      w: Math.round(r.width),
      h: Math.round(r.height),
    };
  };
  const cs = (el: Element | null): CSSStyleDeclaration | null =>
    el ? getComputedStyle(el) : null;

  /** How many line boxes an element occupies, from height ÷ line-height. */
  const countLines = (el: Element | null): number => {
    if (!el) return 0;
    const r = el.getBoundingClientRect();
    const lh = parseFloat(getComputedStyle(el).lineHeight);
    if (!Number.isFinite(lh) || lh <= 0) return r.height > 0 ? 1 : 0;
    return Math.max(1, Math.round(r.height / lh));
  };

  const card = q('#notifications .card, #notifications .settings-card');
  const cardStyle = cs(card);
  const nh = q('#notifications .nh');
  const nhStyle = cs(nh);
  const saved = q('#notifications .saved');
  const savedStyle = cs(saved);
  const savedHeader = saved ? saved.closest('#notifications .nh') : null;
  const savedBox = box(saved);
  const nhBox = box(nh);
  const wrapper = q('#notifications .tw');
  const table = wrapper ? q('table', wrapper) : null;
  const tableStyle = cs(table);
  const wrapperBox = box(wrapper);
  const tableBox = box(table);
  /** Height of the table/wrapper is not collected: it is covered by the
   *  per-row heights, and the prototype has one extra row (Mentions). */
  const wh = (b: Box | null): Pick<Box, 'x' | 'y' | 'w'> | null =>
    b ? { x: b.x, y: b.y, w: b.w } : null;

  const fillsWrapper =
    tableBox !== null && wrapperBox !== null
      ? tableBox.w >= wrapperBox.w - 3
      : false;

  const columns = table
    ? Array.from(table.querySelectorAll('thead th')).map(
        (th) => th.textContent?.trim() ?? '',
      )
    : [];

  const rowsByLabel: Record<string, RowSnap> = {};
  if (table) {
    for (const row of Array.from(table.querySelectorAll('tbody tr'))) {
      const eventCell = q('td.ev', row);
      const labelEl = eventCell ? q('b', eventCell) : null;
      const descEl = eventCell ? q('span', eventCell) : null;
      const label = labelEl?.textContent?.trim() ?? '';
      if (!label) continue;

      const sw = q('[role="switch"]', row);
      const swStyle = cs(sw);
      const knobStyle = sw ? getComputedStyle(sw, '::after') : null;
      const swBox = box(sw);
      const cell = sw ? sw.closest('td') : null;
      const cellBox = box(cell);
      const email: SwitchSnap = sw
        ? {
            present: true,
            checked:
              sw.getAttribute('aria-checked') === 'true' ||
              (sw as HTMLInputElement).checked === true,
            box: swBox,
            centerOffsetX:
              swBox && cellBox
                ? Math.round(swBox.x + swBox.w / 2 - (cellBox.x + cellBox.w / 2))
                : null,
            bg: swStyle?.backgroundColor ?? 'missing',
            radius: swStyle?.borderRadius ?? 'missing',
            knob: {
              w: knobStyle?.width ?? 'missing',
              h: knobStyle?.height ?? 'missing',
              left: knobStyle?.left ?? 'missing',
              bg: knobStyle?.backgroundColor ?? 'missing',
              transform: knobStyle?.transform ?? 'missing',
            },
            label: sw.getAttribute('aria-label'),
          }
        : {
            present: false,
            checked: false,
            box: null,
            centerOffsetX: null,
            bg: 'missing',
            radius: 'missing',
            knob: { w: 'missing', h: 'missing', left: 'missing', bg: 'missing', transform: 'missing' },
            label: null,
          };

      rowsByLabel[label] = {
        label,
        desc: descEl?.textContent?.trim() ?? '',
        labelWeight: cs(labelEl)?.fontWeight ?? 'missing',
        descSize: cs(descEl)?.fontSize ?? 'missing',
        descColor: cs(descEl)?.color ?? 'missing',
        pad: eventCell
          ? (() => {
              const s = cs(eventCell);
              return s
                ? `${s.paddingTop} ${s.paddingRight} ${s.paddingBottom} ${s.paddingLeft}`
                : 'missing';
            })()
          : 'missing',
        labelLines: countLines(labelEl),
        descLines: countLines(descEl),
        height: box(row)?.h ?? null,
        email,
      };
    }
  }

  const hint = q('#notifications p.hint');

  return {
    card: {
      pad: cardStyle
        ? `${cardStyle.paddingTop} ${cardStyle.paddingRight} ${cardStyle.paddingBottom} ${cardStyle.paddingLeft}`
        : 'missing',
      gap: cardStyle ? `${cardStyle.rowGap} ${cardStyle.columnGap}` : 'missing',
      radius: cardStyle?.borderRadius ?? 'missing',
      border: cardStyle
        ? `${cardStyle.borderTopWidth} ${cardStyle.borderTopStyle} ${cardStyle.borderTopColor}`
        : 'missing',
      bg: cardStyle?.backgroundColor ?? 'missing',
      box: box(card),
    },
    nh: nh
      ? {
          display: nhStyle?.display ?? 'missing',
          justify: nhStyle?.justifyContent ?? 'missing',
          gap: nhStyle ? `${nhStyle.rowGap} ${nhStyle.columnGap}` : 'missing',
          box: nhBox,
        }
      : 'missing',
    saved: {
      present: saved !== null,
      inHeader: saved !== null && savedHeader !== null,
      text: saved?.textContent?.trim() ?? 'missing',
      opacity: savedStyle?.opacity ?? 'missing',
      size: savedStyle?.fontSize ?? 'missing',
      color: savedStyle?.color ?? 'missing',
      w: savedBox?.w ?? null,
      h: savedBox?.h ?? null,
      topOffset:
        savedBox && nhBox && savedHeader ? savedBox.y - nhBox.y : null,
      rightOffset:
        savedBox && nhBox && savedHeader ? nhBox.x + nhBox.w - (savedBox.x + savedBox.w) : null,
    },
    table: {
      fillsWrapper,
      borderCollapse: tableStyle?.borderCollapse ?? 'missing',
      box: wh(tableBox),
      wrapperBox: wh(wrapperBox),
    },
    columns,
    rowsByLabel,
    hint: hint?.textContent?.trim() ?? null,
  };
}

/** Reads the prototype's own notifications pane at the current viewport. */
async function readPrototype(page: Page): Promise<Snapshot> {
  await page.goto(`file://${path.join(PROTO_DIR, 'settings.html')}#notifications`);
  await expect(page.locator('#notifications')).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(200);
  return page.evaluate(collect);
}

async function signIn(page: Page): Promise<void> {
  await page.goto(`${BASE_URL}/sign-in`);
  await page.getByLabel('Work email').fill('admin@testcompany.com');
  await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

const EVENTS = [
  { event_type: 'ingestion_complete', email_enabled: true, push_enabled: false },
  { event_type: 'job_failed', email_enabled: true, push_enabled: true },
  { event_type: 'dashboard_stale', email_enabled: true, push_enabled: false },
  { event_type: 'weekly_digest', email_enabled: true, push_enabled: false },
];

function jsonBody(body: unknown, status = 200) {
  return { status, contentType: 'application/json', body: JSON.stringify(body) };
}

interface PutRecord {
  event_type: string;
  email_enabled: boolean | null;
  push_enabled: boolean | null;
}

/**
 * Stubs the notifications HTTP boundary. The layout cases measure geometry,
 * not the transport: the real endpoint path is covered by the contract suite.
 * Without this the pane falls back to its dev seed and the rows are whatever
 * the seed happens to hold.
 */
async function stubNotifications(page: Page): Promise<PutRecord[]> {
  const puts: PutRecord[] = [];
  const items = EVENTS.map((item) => ({ ...item }));
  await page.route('**/api/backend/notifications', (route) => {
    const method = route.request().method();
    if (method === 'GET') {
      void route.fulfill(jsonBody({ contract_version: 1, items }));
      return;
    }
    if (method === 'PUT') {
      const body = route.request().postDataJSON() as PutRecord;
      puts.push(body);
      const item = items.find((i) => i.event_type === body.event_type);
      if (item) {
        if (body.email_enabled !== null) item.email_enabled = body.email_enabled;
        if (body.push_enabled !== null) item.push_enabled = body.push_enabled;
      }
      void route.fulfill(jsonBody({ contract_version: 1, items }));
      return;
    }
    void route.continue();
  });
  return puts;
}

/** Waits until the pane has hydrated from the notifications endpoint. */
async function waitNotificationsReady(page: Page): Promise<void> {
  await expect(
    page.locator('#notifications [role="switch"]').first(),
    'the notifications pane has finished loading',
  ).toBeVisible({ timeout: 15_000 });
}

/** Reads the app's own notifications pane at the current viewport. */
async function readApp(page: Page): Promise<Snapshot> {
  await stubNotifications(page);
  await page.goto(`${BASE_URL}/settings#notifications`);
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await expect(page.locator('#notifications')).toBeVisible();
  await waitNotificationsReady(page);
  await page.evaluate(() => document.fonts.ready);
  // Let the paint settle so the measurement is taken from the stable tree.
  await page.waitForTimeout(200);
  return page.evaluate(collect);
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

/**
 * Removes the approved differences from both snapshots before diffing, so the
 * remaining mismatches are real drift. Each removal is asserted explicitly in
 * the tests below.
 */
function stripApprovedDifferences(proto: Snapshot, app: Snapshot): [Snapshot, Snapshot] {
  const p: Snapshot = JSON.parse(JSON.stringify(proto));
  const a: Snapshot = JSON.parse(JSON.stringify(app));
  // ADR-0014: email-only replaces the prototype's Push column.
  delete (p as { columns?: string[] }).columns;
  delete (a as { columns?: string[] }).columns;
  // ADR-0014: API-driven events replace the sample list; "Mentions" has no
  // such feature and cannot exist in the app. Rows are compared by label, so
  // every remaining row height is compared individually below.
  for (const label of Object.keys(p.rowsByLabel)) {
    if (!(label in a.rowsByLabel)) delete p.rowsByLabel[label];
  }
  for (const label of Object.keys(a.rowsByLabel)) {
    if (!(label in p.rowsByLabel)) delete a.rowsByLabel[label];
  }
  // Without the Push column the Email column sits one 90px column further
  // right; the in-cell centring (centerOffsetX) still must match. The
  // prototype's extra column also squeezes the Event column at narrow widths,
  // so its text wraps where the app's does not and row height then differs by
  // construction (approved column set). Row heights are therefore compared
  // only when both documents lay the same text out over the same number of
  // lines; the line counts are diagnostic and never diffed. Cell padding is
  // compared at every width regardless.
  for (const label of Object.keys(p.rowsByLabel)) {
    const pr = p.rowsByLabel[label];
    const ar = a.rowsByLabel[label];
    if (!pr || !ar) continue;
    if (pr.email.box) pr.email.box.x = null;
    if (ar.email.box) ar.email.box.x = null;
    if (pr.labelLines !== ar.labelLines || pr.descLines !== ar.descLines) {
      pr.height = null;
      ar.height = null;
    }
    delete pr.labelLines;
    delete ar.labelLines;
    delete pr.descLines;
    delete ar.descLines;
  }
  // The push hint is omitted by decision on #390 (it names a channel the pane
  // does not show); asserted explicitly instead of diffed.
  p.hint = null;
  a.hint = null;
  return [p, a];
}

function isApprovedDrift(m: string): boolean {
  // Positional y only: content inside the card starts higher because the
  // approved 18/26 bar title replaces the prototype's 24/30. Matched
  // case-insensitively so `wrapperBox.y` is caught alongside `box.y`.
  return /box\.y:/i.test(m) || m.startsWith('snapshot.card.box.h');
}

test.describe('Notifications pane parity with prototype/settings.html', () => {
  test('card, .nh header, table and switches match the prototype', async ({ page }) => {
    await signIn(page);
    const proto = await readPrototype(page);
    const app = await readApp(page);

    // The prototype's header is a flex row with the Saved indicator flush
    // right; a plain block header loses that structure entirely.
    expect(proto.nh, 'the prototype paints a .nh header').not.toBe('missing');
    expect(app.nh, 'the app paints the same .nh header').not.toBe('missing');
    const { box: protoNhBox, ...protoNhStyles } = proto.nh as Exclude<
      Snapshot['nh'],
      'missing'
    >;
    const { box: appNhBox, ...appNhStyles } = app.nh as Exclude<
      Snapshot['nh'],
      'missing'
    >;
    expect(appNhStyles).toEqual(protoNhStyles);
    // box.y is left to the approved-drift filter below (the 18/26 bar title
    // makes content start higher); width and x must match exactly.
    expect(appNhBox, 'the app header has a box').not.toBeNull();
    expect(appNhBox!.w, 'the header spans the card content box').toBe(protoNhBox!.w);
    expect(appNhBox!.x, 'the header is aligned like the prototype').toBe(protoNhBox!.x);

    // The table must fill the card's content box: this is the "body section
    // shrinks to half wide" regression.
    expect(proto.table.fillsWrapper, 'the prototype table fills its wrapper').toBe(true);
    expect(app.table.fillsWrapper, 'the app table fills its wrapper').toBe(true);
    expect(app.table.borderCollapse, 'tables collapse like the prototype').toBe(
      proto.table.borderCollapse,
    );

    // The Saved indicator lives in the header, flush right, at rest invisible.
    expect(proto.saved.present, 'the prototype always renders #nsaved').toBe(true);
    expect(app.saved.present, 'the app always renders the Saved indicator').toBe(true);
    expect(app.saved.inHeader, 'Saved sits inside the .nh header').toBe(true);
    expect(app.saved.topOffset, 'Saved is flush with the top of the header').toBe(
      proto.saved.topOffset,
    );
    expect(app.saved.rightOffset, 'Saved is flush with the right of the header').toBe(
      proto.saved.rightOffset,
    );

    // The card still fills the centred 840px column.
    expect(app.card.box, 'the app paints a card').not.toBeNull();
    expect(proto.card.box, 'the prototype paints a card').not.toBeNull();
    expect(app.card.box!.w, 'the card fills the centred column').toBe(proto.card.box!.w);
    expect(app.card.box!.x, 'the card is centred like the prototype').toBe(proto.card.box!.x);

    // Approved differences, each pinned here so nobody has to rediscover it:
    expect(proto.columns, 'the prototype draws Event/Email/Push').toEqual([
      'Event',
      'Email',
      'Push',
    ]);
    expect(app.columns, 'ADR-0014: the app draws Event/Email only').toEqual(['Event', 'Email']);
    expect(proto.hint, 'the prototype draws the push hint').toBe(PUSH_HINT);
    expect(app.hint, 'the push hint is omitted (decision on #390)').toBeNull();

    // API-driven events: the app shows the four configured rows, each of which
    // exists in the prototype; "Mentions" (prototype-only) is dropped above.
    expect(
      Object.keys(app.rowsByLabel).sort(),
      'the app rows are the configured event types',
    ).toEqual(['Dashboard stale', 'Ingestion complete', 'Job failed', 'Weekly digest']);

    const [p, a] = stripApprovedDifferences(proto, app);
    const mismatches = diff(p, a).filter((m) => !isApprovedDrift(m));
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('switches hit-test, toggle and save like the prototype', async ({ page }) => {
    // --- The prototype's behaviour: the cell centre is the switch itself.
    await page.goto(`file://${path.join(PROTO_DIR, 'settings.html')}#notifications`);
    await expect(page.locator('#notifications')).toBeVisible();
    await page.waitForTimeout(200);

    const hitSwitch = (cell: Element): boolean => {
      const r = cell.getBoundingClientRect();
      const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      return hit !== null && hit.closest('[role="switch"]') !== null;
    };

    const protoRow = page.locator('#notifications tbody tr').first();
    const protoCell = protoRow.locator('td.c').first();
    expect(
      await protoCell.evaluate(hitSwitch),
      'prototype: the centre of the Email cell hits the switch',
    ).toBe(true);
    const protoSw = protoRow.locator('button.sw').first();
    await expect(protoSw).toHaveAttribute('aria-checked', 'true');
    await protoCell.click();
    await expect(protoSw, 'prototype: clicking the cell toggles the switch').toHaveAttribute(
      'aria-checked',
      'false',
    );
    await protoCell.click();
    await expect(protoSw).toHaveAttribute('aria-checked', 'true');

    // --- The app's behaviour: same hit target, same toggle, then Saved.
    await signIn(page);
    const puts = await stubNotifications(page);
    await page.goto(`${BASE_URL}/settings#notifications`);
    await waitNotificationsReady(page);

    const row = page.locator('#notifications tbody tr').first();
    const cell = row.locator('td.c').first();
    expect(
      await cell.evaluate(hitSwitch),
      'app: the centre of the Email cell hits the switch (a user clicks the visible pill, not a 1px input)',
    ).toBe(true);

    const sw = row.locator('[role="switch"]').first();
    await expect(sw).toHaveAttribute('aria-checked', 'true');
    await cell.click();
    await expect(sw, 'app: clicking the cell toggles the switch').toHaveAttribute(
      'aria-checked',
      'false',
    );
    expect(puts, 'the toggle PUTs the new email state').toEqual([
      { event_type: 'ingestion_complete', email_enabled: false, push_enabled: null },
    ]);

    // Saved appears in the .nh header, then fades after ~2s, as in the
    // prototype's saved() helper.
    const saved = page.locator('#notifications .nh .saved');
    await expect(saved).toBeVisible();
    await expect(saved).toHaveText('Saved');
    await expect(saved).toHaveClass('saved on');
    await expect(saved, 'the Saved indicator fades after two seconds').toHaveClass('saved', {
      timeout: 4_000,
    });

    // Toggle back so the pane ends in the state it started in.
    await cell.click();
    await expect(sw).toHaveAttribute('aria-checked', 'true');
    expect(puts, 'the second toggle PUTs again').toHaveLength(2);
  });
});
