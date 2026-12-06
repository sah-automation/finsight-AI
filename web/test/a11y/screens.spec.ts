import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

/**
 * Screen-level accessibility gate (`phase2_spec.md` §5.5, UI_STANDARDS.md §14).
 *
 * Every screen the app ships is scanned by axe at both project widths (390 and
 * 1280). A **serious** or **critical** violation fails the build; moderate and
 * minor findings are reported but do not block, which is the gate the spec
 * defines ("zero serious/critical").
 *
 * The component-level pass lives in `test/a11y/*.test.tsx`; this spec catches
 * what only exists in the real browser — the shell, real focus, real computed
 * contrast, and the dev-server mocks.
 */

const BLOCKING = new Set(['serious', 'critical']);

/** Runs axe over the current document and fails on serious/critical. */
async function expectNoSeriousViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations
    .filter((violation) => BLOCKING.has(violation.impact ?? ''))
    .map((violation) => `${violation.impact}: ${violation.id} — ${violation.help} [${violation.nodes.map((node) => node.target.join(' ')).join(', ')}]`);

  expect(blocking, 'axe must report zero serious or critical violations').toEqual([]);
}

/** Signs in through the real form, the way a user does. */
async function signIn(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/sign-in');
  await page.getByLabel('Work email').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

/** Waits for fonts and hydration so axe scans a settled document. */
async function settle(page: Page): Promise<void> {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(500);
}

const ADMIN = ['admin@testcompany.com', 'YourPassword123!'] as const;
const COMPANY_ADMIN = ['companyadmin@testcompany.com', 'YourPassword123!'] as const;

test('sign-in screen has no serious violations', async ({ page }) => {
  await page.goto('/sign-in');
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('sign-in error state has no serious violations', async ({ page }) => {
  await page.goto('/sign-in');
  await page.getByLabel('Work email').fill('someone@testcompany.com');
  await page.getByLabel('Password', { exact: true }).fill('wrong-password');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  // Use getByText with the exact error message to avoid matching the Next.js route announcer (also role="alert")
  // Uses findByText to wait for the async error message to appear
  await expect(
    page.getByText('That email or password doesn\u2019t match. Check both and try again.')
  ).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('ask screen has no serious violations', async ({ page }) => {
  await signIn(page, ...ADMIN);
  await page.goto('/ask');
  await expect(page.getByRole('heading', { level: 1, name: 'Ask' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('dashboard screen has no serious violations', async ({ page }) => {
  await signIn(page, ...ADMIN);
  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('charts screen has no serious violations', async ({ page }) => {
  await signIn(page, ...ADMIN);
  await page.goto('/charts');
  await expect(page.getByRole('heading', { level: 1, name: 'Charts' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('documents screen has no serious violations', async ({ page }) => {
  await signIn(page, ...ADMIN);
  await page.goto('/documents');
  await expect(page.getByRole('heading', { level: 1, name: 'Documents' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('upload screen has no serious violations', async ({ page }) => {
  await signIn(page, ...ADMIN);
  await page.goto('/upload');
  await expect(page.getByRole('heading', { level: 1, name: 'Upload document' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('settings profile pane has no serious violations', async ({ page }) => {
  await signIn(page, ...COMPANY_ADMIN);
  await page.goto('/settings');
  await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('settings users pane has no serious violations', async ({ page }) => {
  await signIn(page, ...COMPANY_ADMIN);
  await page.goto('/settings#users');
  await expect(page.getByRole('heading', { name: 'Users', exact: true })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('settings audit pane has no serious violations', async ({ page }) => {
  await signIn(page, ...COMPANY_ADMIN);
  await page.goto('/settings#audit');
  await expect(page.getByRole('heading', { name: 'Audit log' })).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});

test('access-denied screen has no serious violations', async ({ page }) => {
  await signIn(page, 'restricted@testcompany.com', 'password123');
  await page.goto('/ask');
  await page.waitForURL(/\/permission-denied$/);
  await expect(
    page.getByRole('heading', { level: 1, name: 'You don’t have access to this.' }),
  ).toBeVisible();
  await settle(page);
  await expectNoSeriousViolations(page);
});
