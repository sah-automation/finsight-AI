/**
 * Settings screen parity — `web/src/app/(app)/settings` vs `prototype/settings.html`.
 *
 * The prototype is the binding visual source (phase2_spec §5, UI_STANDARDS §8):
 * a full-width page bar, then a centred 840px column holding one bordered card
 * per section, the profile fields, the lock line and the 900px tab strip.
 *
 * This spec is the feedback loop for the Profile pane. It loads the prototype
 * HTML and the running app at the same viewport, reads the computed styles and
 * boxes of the same elements from both, and diffs them — so it goes red when
 * the header, the card geometry, the lock icon or the read-only Company/Role
 * fields drift from the prototype at any width.
 *
 * Runs against the dev server on port 3210 (same harness as snapshots).
 */

import path from 'node:path';
import { expect, test, type Page } from '@playwright/test';

const PROTO_DIR = path.join(__dirname, '..', '..', 'prototype');
// Must be `localhost`, not `127.0.0.1`: only `localhost` hydrates (see
// playwright.config.ts).
const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3210}`;

const LOCK_LINE = 'Company and role are set by your administrator.';

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** The measurements both documents must agree on. */
interface Snapshot {
  header: { pad: string; bg: string; borderBottom: string; box: Box | null };
  h1: { size: string; weight: string; line: string; tracking: string; color: string };
  body: { pad: string };
  wrap: { maxWidth: string; box: Box | null };
  card: {
    pad: string;
    gap: string;
    radius: string;
    border: string;
    bg: string;
    visibleChildren: number;
    box: Box | null;
  };
  avatarRow: { box: Box | null };
  avatar: { size: string; radius: string; bg: string };
  avatarButtonHeights: string[];
  hint: { text: string; marginTop: string };
  grid: { cols: string; gap: string };
  inputs: { height: string; readOnlyCount: number; readOnlyBg: string; readOnlyColor: string };
  lock: { text: string; display: string; size: string; color: string };
  lockIcon: {
    viewBox: string;
    fill: string;
    stroke: string;
    strokeWidth: string;
    shapes: string[];
  };
  actions: { justify: string; gap: string; buttonHeights: string[] };
  tabs: { display: string; position: string; linkHeight: string };
}

/**
 * Runs inside both documents. Selectors are the class names the prototype and
 * the app share; only the card class differs (`.card` vs `.settings-card`).
 */
function collect(): Snapshot {
  const q = (selector: string): Element | null => document.querySelector(selector);
  const all = (selector: string): Element[] => Array.from(document.querySelectorAll(selector));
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

  const header = q('header.bar');
  const headerStyle = cs(header);
  const h1Style = cs(q('header.bar h1'));
  const bodyStyle = cs(q('.body'));
  const wrap = q('.wrap');
  const card = q('#profile .card, #profile .settings-card');
  const cardStyle = cs(card);
  const avatarRow = q('#profile .avrow');
  const avatar = q('#profile .avbig');
  const avatarStyle = cs(avatar);
  const hint = q('#profile p.hint');
  const grid = q('#profile .two');
  const gridStyle = cs(grid);
  const gridInputs = all('#profile .two input');
  const readOnly = gridInputs.filter((input) => input.hasAttribute('readonly'));
  const readOnlyStyle = cs(readOnly[0] ?? null);
  const lock = q('#profile .lock');
  const lockStyle = cs(lock);
  const lockIcon = q('#profile .lock svg');
  const lockIconStyle = cs(lockIcon);
  const actions = q('#profile .actions');
  const actionsStyle = cs(actions);
  const tabs = q('.sub');
  const tabsStyle = cs(tabs);

  const shapes = (svg: Element | null): string[] => {
    if (!svg) return [];
    const out: string[] = [];
    for (const use of Array.from(svg.querySelectorAll('use'))) {
      const href = use.getAttribute('href') ?? '';
      if (!href.startsWith('#')) continue;
      const target = document.getElementById(href.slice(1));
      for (const child of Array.from(target?.children ?? [])) {
        out.push(child.outerHTML.replace(/\s+/g, ' ').trim());
      }
    }
    for (const shape of Array.from(svg.querySelectorAll('path, rect, circle, line'))) {
      out.push(shape.outerHTML.replace(/\s+/g, ' ').trim());
    }
    return out;
  };

  /** A `<svg>` may carry no viewBox itself but reference a `<symbol>` via
     `<use href="#sym">`; the symbol's viewBox is the effective one painted. */
  const svgViewBox = (svg: Element | null): string => {
    if (!svg) return 'missing';
    const own = svg.getAttribute('viewBox');
    if (own) return own;
    for (const use of Array.from(svg.querySelectorAll('use'))) {
      const href = use.getAttribute('href') ?? '';
      if (!href.startsWith('#')) continue;
      const target = document.getElementById(href.slice(1));
      if (target?.tagName === 'symbol') {
        const sym = target.getAttribute('viewBox');
        if (sym) return sym;
      }
    }
    return 'missing';
  };

  const visibleChildren = card
    ? Array.from(card.children).filter(
        (child) => getComputedStyle(child).display !== 'none',
      ).length
    : 0;

  return {
    header: {
      pad: headerStyle
        ? `${headerStyle.paddingTop} ${headerStyle.paddingRight} ${headerStyle.paddingBottom} ${headerStyle.paddingLeft}`
        : 'missing',
      bg: headerStyle?.backgroundColor ?? 'missing',
      borderBottom: headerStyle
        ? `${headerStyle.borderBottomWidth} ${headerStyle.borderBottomStyle} ${headerStyle.borderBottomColor}`
        : 'missing',
      box: box(header),
    },
    h1: {
      size: h1Style?.fontSize ?? 'missing',
      weight: h1Style?.fontWeight ?? 'missing',
      line: h1Style?.lineHeight ?? 'missing',
      tracking: h1Style?.letterSpacing ?? 'missing',
      color: h1Style?.color ?? 'missing',
    },
    body: {
      pad: bodyStyle
        ? `${bodyStyle.paddingTop} ${bodyStyle.paddingRight} ${bodyStyle.paddingBottom} ${bodyStyle.paddingLeft}`
        : 'missing',
    },
    wrap: {
      maxWidth: cs(wrap)?.maxWidth ?? 'missing',
      box: box(wrap),
    },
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
      visibleChildren,
      box: box(card),
    },
    avatarRow: { box: box(avatarRow) },
    avatar: {
      size: avatarStyle ? `${avatarStyle.width} x ${avatarStyle.height}` : 'missing',
      radius: avatarStyle?.borderRadius ?? 'missing',
      bg: avatarStyle?.backgroundColor ?? 'missing',
    },
    avatarButtonHeights: all('#profile .avrow button').map(
      (button) => cs(button)?.height ?? 'missing',
    ),
    hint: {
      text: hint?.textContent?.trim() ?? 'missing',
      marginTop: cs(hint)?.marginTop ?? 'missing',
    },
    grid: {
      cols: gridStyle?.gridTemplateColumns ?? 'missing',
      gap: gridStyle ? `${gridStyle.rowGap} ${gridStyle.columnGap}` : 'missing',
    },
    inputs: {
      height: cs(gridInputs[0] ?? null)?.height ?? 'missing',
      readOnlyCount: readOnly.length,
      readOnlyBg: readOnlyStyle?.backgroundColor ?? 'missing',
      readOnlyColor: readOnlyStyle?.color ?? 'missing',
    },
    lock: {
      text: lock?.textContent?.trim() ?? 'missing',
      display: lockStyle?.display ?? 'missing',
      size: lockStyle?.fontSize ?? 'missing',
      color: lockStyle?.color ?? 'missing',
    },
    lockIcon: {
      viewBox: svgViewBox(lockIcon),
      fill: lockIconStyle?.fill ?? 'missing',
      stroke: lockIconStyle?.stroke ?? 'missing',
      strokeWidth: lockIconStyle?.strokeWidth ?? 'missing',
      shapes: shapes(lockIcon),
    },
    actions: {
      justify: actionsStyle?.justifyContent ?? 'missing',
      gap: actionsStyle?.columnGap ?? 'missing',
      buttonHeights: all('#profile .actions button').map(
        (button) => cs(button)?.height ?? 'missing',
      ),
    },
    tabs: {
      display: tabsStyle?.display ?? 'missing',
      position: tabsStyle?.position ?? 'missing',
      linkHeight: cs(q('.sub a'))?.height ?? 'missing',
    },
  };
}

/** Reads the prototype's own profile pane at the current viewport. */
async function readPrototype(page: Page): Promise<Snapshot> {
  await page.goto(`file://${path.join(PROTO_DIR, 'settings.html')}#profile`);
  await expect(page.locator('#profile')).toBeVisible();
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

/** Waits until the pane has hydrated from the profile endpoint. */
async function waitProfileReady(page: Page): Promise<void> {
  await expect(
    page.locator('#profile [data-state="ready"]'),
    'the profile pane has finished loading',
  ).toBeVisible({ timeout: 15_000 });
}

/** Reads the app's own profile pane at the current viewport. */
async function readApp(page: Page): Promise<Snapshot> {
  await stubProfile(page);
  await page.goto(`${BASE_URL}/settings#profile`);
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await expect(page.locator('#profile')).toBeVisible();
  await waitProfileReady(page);
  await page.evaluate(() => document.fonts.ready);
  // Let the paint settle so the measurement is taken from the stable tree.
  await page.waitForTimeout(200);
  return page.evaluate(collect);
}

const PROFILE = {
  contract_version: 1,
  name: 'Priya Nair',
  email: 'admin@testcompany.com',
  company_name: 'Test Company',
  role: 'corporate_finance_planners',
  role_name: 'Corporate Finance Planners',
  photo_url: null,
  email_pending: false,
};

function jsonBody(body: unknown, status = 200) {
  return { status, contentType: 'application/json', body: JSON.stringify(body) };
}

/**
 * Stubs the profile HTTP boundary. The layout cases measure geometry, not the
 * transport: the real endpoint path is covered by the contract suite, and the
 * generated-client adapter by its own unit tests. Without this the pane sits
 * in its error state and the card grows an extra line.
 */
async function stubProfile(
  page: Page,
  overrides: Partial<typeof PROFILE> = {},
): Promise<void> {
  await page.route('**/api/backend/profile', (route) => {
    if (route.request().method() === 'GET') {
      void route.fulfill(jsonBody({ ...PROFILE, ...overrides }));
      return;
    }
    void route.continue();
  });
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

test.describe('Settings screen parity with prototype/settings.html', () => {
  test('page bar, centred column and card geometry match the prototype', async ({
    page,
  }) => {
    await signIn(page);
    const proto = await readPrototype(page);
    const app = await readApp(page);

    // The page bar must be the prototype's full-width bar, not a heading that
    // sits inside the padded content column.
    expect(proto.header.box, 'the prototype paints a page bar').not.toBeNull();
    expect(app.header.box, 'the app must paint a page bar').not.toBeNull();
    expect(app.header.box!.x, 'the bar starts at the left edge of the main area').toBe(
      proto.header.box!.x,
    );
    expect(app.header.box!.w, 'the bar spans the full main area').toBe(
      proto.header.box!.w,
    );

    // The 840px centred column is what fixes the card's width.
    expect(app.wrap.maxWidth, 'the settings column is capped at 840px').toBe('840px');
    expect(app.card.box!.w, 'the card fills the centred column').toBe(
      proto.card.box!.w,
    );
    expect(app.card.box!.x, 'the card is centred like the prototype').toBe(
      proto.card.box!.x,
    );
    expect(app.card.box!.h, 'the card is as tall as the prototype card').toBeLessThanOrEqual(
      proto.card.box!.h + 2,
    );
    expect(app.card.box!.h, 'the card is as tall as the prototype card').toBeGreaterThanOrEqual(
      proto.card.box!.h - 2,
    );

    const mismatches = diff(proto, app).filter(
      // Intentional divergences from the binding prototype (user-approved):
      // - Settings page title uses 18/26 (text-lg, matching /ask) rather than
      //   the prototype's 24/30 (.bar h1). This cascades into h1.line,
      //   h1.tracking and header.box.h, and therefore card.box.y (content
      //   starts higher when the bar is shorter).
      // - header.box.y / wrap.box.* differ because the app renders inside the
      //   shared Shell (mobile pt-12 + fixed MobileHeader) while the prototype
      //   is a standalone page.
      (m) =>
        !m.startsWith('snapshot.h1.') &&
        !m.startsWith('snapshot.header.box.h') &&
        !m.startsWith('snapshot.header.box.y') &&
        !m.startsWith('snapshot.wrap.box.') &&
        !m.startsWith('snapshot.card.box.y') &&
        !m.startsWith('snapshot.avatarRow.box.y'),
    );
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('profile card contents match the prototype', async ({ page }) => {
    await signIn(page);
    const proto = await readPrototype(page);
    const app = await readApp(page);

    expect(app.card.visibleChildren, 'the card holds the prototype children').toBe(
      proto.card.visibleChildren,
    );
    expect(app.avatarButtonHeights, 'avatar buttons are the small size').toEqual(
      proto.avatarButtonHeights,
    );
    expect(app.actions.buttonHeights, 'action buttons are the prototype size').toEqual(
      proto.actions.buttonHeights,
    );
    expect(app.hint.text, 'the avatar hint copy').toBe(proto.hint.text);

    const mismatches = diff(proto, app).filter(
      // Intentional divergences from the binding prototype (user-approved):
      // - Settings page title uses 18/26 (text-lg, matching /ask) rather than
      //   the prototype's 24/30 (.bar h1). This cascades into h1.line,
      //   h1.tracking and header.box.h, and therefore card.box.y (content
      //   starts higher when the bar is shorter).
      // - header.box.y / wrap.box.* differ because the app renders inside the
      //   shared Shell (mobile pt-12 + fixed MobileHeader) while the prototype
      //   is a standalone page.
      (m) =>
        !m.startsWith('snapshot.h1.') &&
        !m.startsWith('snapshot.header.box.h') &&
        !m.startsWith('snapshot.header.box.y') &&
        !m.startsWith('snapshot.wrap.box.') &&
        !m.startsWith('snapshot.card.box.y') &&
        !m.startsWith('snapshot.avatarRow.box.y'),
    );
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('lock line, lock icon and read-only Company/Role match the prototype', async ({
    page,
  }) => {
    await signIn(page);
    const proto = await readPrototype(page);
    const app = await readApp(page);

    expect(app.lock.text, 'the lock line copy').toBe(LOCK_LINE);
    // The prototype draws the lock on a 24-unit grid (`<symbol viewBox="0 0 24
    // 24">` scaled into a 16px box). An inline SVG without a viewBox paints the
    // same path data unscaled and clips it to 16px.
    expect(app.lockIcon.viewBox, 'the lock icon keeps the prototype viewBox').toBe(
      '0 0 24 24',
    );
    expect(app.inputs.readOnlyCount, 'Company and Role are read only').toBe(2);

    const mismatches = diff(proto, app).filter(
      // Intentional divergences from the binding prototype (user-approved):
      // - Settings page title uses 18/26 (text-lg, matching /ask) rather than
      //   the prototype's 24/30 (.bar h1). This cascades into h1.line,
      //   h1.tracking and header.box.h, and therefore card.box.y (content
      //   starts higher when the bar is shorter).
      // - header.box.y / wrap.box.* differ because the app renders inside the
      //   shared Shell (mobile pt-12 + fixed MobileHeader) while the prototype
      //   is a standalone page.
      (m) =>
        !m.startsWith('snapshot.h1.') &&
        !m.startsWith('snapshot.header.box.h') &&
        !m.startsWith('snapshot.header.box.y') &&
        !m.startsWith('snapshot.wrap.box.') &&
        !m.startsWith('snapshot.card.box.y') &&
        !m.startsWith('snapshot.avatarRow.box.y'),
    );
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('profile pane behaves like the prototype', async ({ page }) => {
    await signIn(page);
    await stubProfile(page);
    await page.goto(`${BASE_URL}/settings#profile`);
    await waitProfileReady(page);

    const company = page.locator('#profile input[readonly]').first();
    await expect(company, 'Company is read only').toHaveAttribute('readonly', '');
    expect(
      await company.evaluate((el: HTMLInputElement) => el.readOnly),
      'the browser itself refuses typing into a read-only control',
    ).toBe(true);

    // Save stays disabled until something changes, exactly as the prototype
    // draws it, and the validation errors are the prototype's visible copy.
    const save = page.getByRole('button', { name: 'Save changes' });
    await expect(save).toBeDisabled();
    await page.getByLabel('Full name').fill('');
    await save.click();
    await expect(page.getByText('Enter your name.')).toBeVisible();

    // The 900px and down tab strip is how a phone reaches the other panes.
    const tabs = page.locator('nav.sub');
    const width = page.viewportSize()!.width;
    if (width <= 900) {
      await expect(tabs, 'the tab strip is shown on small screens').toBeVisible();
      await tabs.getByRole('link', { name: 'Notifications' }).click();
      await expect(page.locator('#notifications')).toBeVisible();
      await expect(page.locator('#profile')).toBeHidden();
    } else {
      await expect(tabs, 'desktop sections live in the sidebar').toBeHidden();
    }
  });

  // These browser cases stub only the HTTP boundary. The real backend path is
  // exercised against the composed ASGI app in tests/contract/test_profile_endpoint.py,
  // and the generated-client adapter is covered in src/lib/profile/api.test.ts.
  test('profile fields come from the self-scoped API', async ({ page }) => {
    await signIn(page);
    await page.route('**/api/backend/profile', (route) => {
      if (route.request().method() === 'GET') {
        void route.fulfill(jsonBody({ ...PROFILE, name: 'Alex Example' }));
        return;
      }
      void route.continue();
    });
    await page.goto(`${BASE_URL}/settings#profile`);
    await waitProfileReady(page);

    await expect(page.getByLabel('Full name')).toHaveValue('Alex Example');
    await expect(page.getByLabel('Email', { exact: true })).toHaveValue('admin@testcompany.com');
    await expect(page.getByRole('button', { name: 'Save changes' })).toBeDisabled();
  });

  test('save calls PATCH and persists the returned name', async ({ page }) => {
    await signIn(page);
    let current = { ...PROFILE };
    let savedName: string | null = null;
    await page.route('**/api/backend/profile', (route) => {
      const method = route.request().method();
      if (method === 'GET') {
        void route.fulfill(jsonBody(current));
      } else if (method === 'PATCH') {
        savedName = (route.request().postDataJSON() as { name: string }).name;
        current = { ...current, name: savedName };
        void route.fulfill(jsonBody(current));
      } else {
        void route.continue();
      }
    });
    await page.goto(`${BASE_URL}/settings#profile`);
    await waitProfileReady(page);

    await page.getByLabel('Full name').fill('Priya Sharma');
    const save = page.getByRole('button', { name: 'Save changes' });
    await expect(save).toBeEnabled();
    await save.click();

    await expect(page.getByText('Profile saved.')).toBeVisible();
    expect(savedName, 'PATCH carries the edited name').toBe('Priya Sharma');
    await expect(page.getByLabel('Full name')).toHaveValue('Priya Sharma');
  });

  test('a verification code appears only after the request succeeds', async ({ page }) => {
    await signIn(page);
    let codeRequest = false;
    let verified = false;
    let current = { ...PROFILE };
    await page.route('**/api/backend/profile', (route) => {
      if (route.request().method() === 'GET') {
        void route.fulfill(jsonBody(current));
      } else {
        void route.continue();
      }
    });
    await page.route('**/api/backend/profile/email-change', (route) => {
      codeRequest = true;
      void route.fulfill(jsonBody({ ...PROFILE, email_pending: true }));
    });
    await page.route('**/api/backend/profile/email-verify', (route) => {
      verified = (route.request().postDataJSON() as { code: string }).code === '123456';
      current = { ...current, email: 'new@example.com', email_pending: false };
      void route.fulfill(jsonBody(current));
    });
    await page.goto(`${BASE_URL}/settings#profile`);
    await waitProfileReady(page);

    await expect(page.getByLabel('Verification code')).toBeHidden();
    await page.getByLabel('Email', { exact: true }).fill('new@example.com');
    await page.getByRole('button', { name: 'Save changes' }).click();

    await expect(page.getByText('We sent a 6-digit code to new@example.com.')).toBeVisible();
    expect(codeRequest, 'the code was requested').toBe(true);
    await expect(page.getByLabel('Verification code')).toBeVisible();

    await page.getByLabel('Verification code').fill('123');
    await page.getByRole('button', { name: 'Verify email' }).click();
    await expect(page.getByText('Enter the 6-digit code.')).toBeVisible();
    expect(verified, 'an incomplete code is never submitted').toBe(false);

    await page.getByLabel('Verification code').fill('123456');
    await page.getByRole('button', { name: 'Verify email' }).click();
    await expect(page.getByText('Email updated.')).toBeVisible();
    await expect(page.getByLabel('Email', { exact: true })).toHaveValue('new@example.com');
    expect(verified, 'the verified code was submitted').toBe(true);
  });

  test('a bad photo file shows the approved red hint', async ({ page }) => {
    await signIn(page);
    await page.route('**/api/backend/profile', (route) => {
      if (route.request().method() === 'GET') {
        void route.fulfill(jsonBody(PROFILE));
      } else {
        void route.continue();
      }
    });
    await page.goto(`${BASE_URL}/settings#profile`);
    await waitProfileReady(page);

    await page.locator('input[type=file]').setInputFiles({
      name: 'notes.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from('not a photo'),
    });
    await expect(page.getByText('Use a PNG or JPG up to 2 MB.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save changes' })).toBeDisabled();
  });
});
