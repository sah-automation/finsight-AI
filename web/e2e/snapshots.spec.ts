import { readFile } from 'node:fs/promises';
import path from 'node:path';

import { expect, test, type Page } from '@playwright/test';

/**
 * Approved UI snapshots for the app shell, sign-in and access-denied screens.
 *
 * Every test runs once per width project (390, 768, 1280) and rewrites
 * `snapshots/<screen>/<width>.png`. There is no pixel-diff threshold: a human
 * approves the PNGs in `snapshots/APPROVALS.md` (ADR-0014).
 */
const PNG_SIGNATURE = '89504e470d0a1a0a'; // pragma: allowlist secret

/** Waits for fonts and the first paint to settle before capturing. */
async function settle(page: Page): Promise<void> {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(200);
}

/** Captures the page and proves the file is a PNG of the project's width. */
async function capture(page: Page, screen: string): Promise<void> {
  const width = page.viewportSize()?.width;
  expect(width, 'each project fixes the viewport width').toBeDefined();

  const file = path.join(__dirname, '..', 'snapshots', screen, `${width}.png`);
  await page.screenshot({ path: file, fullPage: true, animations: 'disabled' });

  const bytes = await readFile(file);
  expect(bytes.subarray(0, 8).toString('hex')).toBe(PNG_SIGNATURE);
  expect(bytes.readUInt32BE(16), 'captured at the project width').toBe(width);
  expect(bytes.length, 'the capture is not blank').toBeGreaterThan(10_000);
}

async function signIn(
  page: Page,
  email: string,
  password: string,
): Promise<void> {
  await page.goto('/sign-in');
  await page.getByLabel('Work email').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

function previousMonthValue(): string {
  const now = new Date();
  const previous = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  return `${previous.getUTCFullYear()}-${String(previous.getUTCMonth() + 1).padStart(2, '0')}`;
}

async function openCostPane(page: Page, fixtures: CostSnapshotFixtures = {}): Promise<void> {
  // Sysadmins land on Settings immediately after sign-in, so stub before that.
  await stubCostSnapshot(page, fixtures);
  await signIn(page, 'companyadmin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings#cost');
  await expect(page.locator('#cost .seats .seat')).toHaveCount(4);
}

interface CostSnapshotFixtures {
  summary?: Record<string, unknown>;
  budget?: Record<string, unknown>;
  serviceItems?: unknown[];
  modelItems?: unknown[];
  dailyItems?: unknown[];
  /** Applied only to the previous-month option. */
  historical?: Omit<CostSnapshotFixtures, 'historical'>;
}

/** Feeds the Cost pane the same API shapes the live endpoints publish. */
async function stubCostSnapshot(page: Page, fixtures: CostSnapshotFixtures = {}): Promise<void> {
  const now = new Date();
  const month = `${now.getUTCFullYear()}-${String(now.getUTCMonth() + 1).padStart(2, '0')}`;
  await page.route('**/api/backend/cost/**', async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const requestedMonth = url.searchParams.get('month') ?? month;
    const overrides = requestedMonth === month ? fixtures : (fixtures.historical ?? {});
    let body: unknown;
    if (pathname.endsWith('/summary')) {
      body = {
        contract_version: 1,
        month: requestedMonth,
        total_usd: '38.42',
        budget_usd: '50.00',
        budget_used_pct: 77,
        currency: 'USD',
        questions_answered: 4,
        documents_processed: 7,
        cost_per_question_usd: '0.480',
        ...overrides.summary,
      };
    } else if (pathname.endsWith('/by-service')) {
      body = {
        contract_version: 1,
        month: requestedMonth,
        total_usd: '38.42',
        items: overrides.serviceItems ?? [
          { service: 'Model inference', usage: 12840, cost_usd: '22.10', share_pct: 57.6 },
          { service: 'Document reading', usage: 96, cost_usd: '9.60', share_pct: 25.0 },
          { service: 'Hosting', usage: 730, cost_usd: '6.72', share_pct: 17.5 },
        ],
      };
    } else if (pathname.endsWith('/by-model')) {
      body = {
        contract_version: 1,
        month: requestedMonth,
        total_usd: '38.42',
        items: overrides.modelItems ?? [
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
    } else if (pathname.endsWith('/daily')) {
      body = {
        contract_version: 1,
        month: requestedMonth,
        items: overrides.dailyItems ?? [
          { date: `${requestedMonth}-01`, cost_usd: '1.42' },
          { date: `${requestedMonth}-02`, cost_usd: '2.10' },
          { date: `${requestedMonth}-03`, cost_usd: '1.85' },
          { date: `${requestedMonth}-04`, cost_usd: '2.30' },
          { date: `${requestedMonth}-05`, cost_usd: '1.95' },
        ],
      };
    } else {
      body = {
        contract_version: 1,
        month: requestedMonth,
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
        ...overrides.budget,
      };
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(body),
    });
  });
}

test('sign-in screen', async ({ page }) => {
  await page.goto('/sign-in');

  await expect(page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible();

  await settle(page);
  await capture(page, 'sign-in');
});

test('upload screen', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/upload');

  await expect(page.getByRole('heading', { level: 1, name: 'Upload document' })).toBeVisible();
  await expect(page.getByRole('radio', { name: 'New', exact: true })).toBeVisible();
  await expect(page.getByRole('radio', { name: 'Update', exact: true })).toBeVisible();

  await settle(page);
  await capture(page, 'upload');
});

test('documents screen', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/documents');

  await expect(page.getByRole('heading', { level: 1, name: 'Documents' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Library' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Recycle bin (2)' })).toBeVisible();
  await expect(page.getByText('8 documents')).toBeVisible();
  await expect(page.getByText('Supplier contract, Apex Freight')).toBeVisible();

  await settle(page);
  await capture(page, 'documents');
});

test('app shell', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await expect(page).toHaveURL(/\/ask$/);
  await expect(page.getByRole('main')).toBeVisible();

  const width = page.viewportSize()!.width;
  if (width >= 900) {
    await expect(
      page.getByRole('navigation', { name: 'Primary navigation' }),
    ).toBeVisible();
  } else {
    await expect(page.getByRole('button', { name: 'Open menu' })).toBeVisible();
  }

  await settle(page);
  await capture(page, 'app-shell');
});

test('ask screen', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/ask');
  await expect(page).toHaveURL(/\/ask$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Ask' })).toBeVisible();
  await expect(page.getByPlaceholder('Ask about your documents')).toBeVisible();

  await settle(page);
  await capture(page, 'ask');
});

test('access-denied screen', async ({ page }) => {
  await signIn(page, 'restricted@testcompany.com', 'password123');

  await page.goto('/ask');
  await expect(page).toHaveURL(/\/permission-denied$/);
  await expect(
    page.getByRole('heading', { level: 1, name: 'You don’t have access to this.' }),
  ).toBeVisible();

  await settle(page);
  await capture(page, 'access-denied');
});

test('settings screen — profile pane', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings');

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: 'Profile', exact: true })).toBeVisible();
  await expect(page.getByText('Your name, email and photo.')).toBeVisible();

  await settle(page);
  await capture(page, 'settings');
});

test('settings screen — users pane', async ({ page }) => {
  await signIn(page, 'companyadmin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings#users');

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.locator('#users .seats .seat')).toHaveCount(4);

  await settle(page);
  await capture(page, 'settings-users');
});

test('settings screen — audit log pane', async ({ page }) => {
  await signIn(page, 'companyadmin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings#audit');

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.getByText('Read only. Entries can’t be edited or deleted.')).toBeVisible();

  await settle(page);
  await capture(page, 'settings-audit');
});

test('settings screen — cost view pane', async ({ page }) => {
  await openCostPane(page);

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.locator('#cost .seats .seat')).toHaveCount(4);
  await expect(page.locator('#cost .seats')).toContainText('USD 38.42');
  await expect(page.locator('#cost .seats')).toContainText('USD 0.480');
  await expect(page.locator('#cost #crc')).toContainText(
    '3.5% gap, within the 7% limit.',
  );

  await settle(page);
  await capture(page, 'settings-cost');
});

test('cost view reports a bill gap above tolerance', async ({ page }) => {
  await openCostPane(page, {
    budget: {
      reconcile_tolerance_percent: 7,
      reconciliation: {
        estimated_total_usd: '38.42',
        provider_billed_usd: '40.00',
        gap_percent: 12.4,
        tolerance_percent: 7,
        within_tolerance: false,
      },
    },
  });

  await expect(page.locator('#cost #crc')).toHaveText(
    'Last compared with the real bills: 12.4% gap, above the 7% limit.',
  );
});

test('cost view reports an absent provider bill without a zero gap', async ({ page }) => {
  await openCostPane(page, {
    budget: {
      reconcile_tolerance_percent: 7,
      reconciliation: {
        estimated_total_usd: '38.42',
        provider_billed_usd: null,
        gap_percent: null,
        tolerance_percent: null,
        within_tolerance: false,
      },
    },
  });

  await expect(page.locator('#cost #crc')).toHaveText(
    'No provider bill is available for this month. Estimated spend is compared with the 7% limit when a bill arrives.',
  );
});

test('cost view hides cost per question when no questions were answered', async ({ page }) => {
  await openCostPane(page, {
    summary: {
      total_usd: '0.00',
      budget_usd: null,
      budget_used_pct: null,
      questions_answered: 0,
      documents_processed: 0,
      cost_per_question_usd: null,
    },
  });

  const costPerQuestion = page.locator('#cost .seats .seat').nth(3);
  await expect(costPerQuestion).toContainText('Cost per question');
  await expect(costPerQuestion.locator('.num')).toHaveText('—');
});

test('cost view reads an empty previous month from the API', async ({ page }) => {
  await openCostPane(page, {
    historical: {
      summary: {
        total_usd: '0.00',
        budget_usd: null,
        budget_used_pct: null,
        questions_answered: 0,
        documents_processed: 0,
        cost_per_question_usd: null,
      },
      budget: {
        current_spend_usd: '0.00',
        monthly_budget_usd: null,
        remaining_usd: null,
        percent_used: null,
        reconcile_tolerance_percent: 7,
        reconciliation: {
          estimated_total_usd: '0.00',
          provider_billed_usd: null,
          gap_percent: null,
          tolerance_percent: null,
          within_tolerance: false,
        },
      },
      serviceItems: [],
      modelItems: [],
      dailyItems: [],
    },
  });

  await page.locator('#cost-month').selectOption(previousMonthValue());

  await expect(page.locator('#cost .seats .seat').nth(0).locator('.num')).toHaveText('USD 0.00');
  await expect(page.locator('#cost .seats .seat').nth(1).locator('.num')).toHaveText('0');
  await expect(page.locator('#cost .seats .seat').nth(2).locator('.num')).toHaveText('0');
  await expect(page.locator('#cost .seats .seat').nth(3).locator('.num')).toHaveText('—');
  await expect(page.locator('#cost #crc')).toContainText('No provider bill is available');
  await expect(page.locator('#cost .tw').first().locator('tbody tr')).toHaveCount(0);
  await expect(page.locator('#cost .tw').last().locator('tbody tr')).toHaveCount(0);
});

test('dashboard screen', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/dashboard');

  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
  await expect(page.getByText('Revenue')).toBeVisible();

  await settle(page);
  await capture(page, 'dashboard');
});

test('charts screen', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/charts');

  await expect(page.getByRole('heading', { level: 1, name: 'Charts' })).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Build a chart' }),
  ).toBeVisible();

  await settle(page);
  await capture(page, 'charts');
});
