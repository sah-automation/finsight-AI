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
  await signIn(page, 'sysadmin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings#users');

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.locator('#users .seats .seat')).toHaveCount(4);

  await settle(page);
  await capture(page, 'settings-users');
});

test('settings screen — audit log pane', async ({ page }) => {
  await signIn(page, 'sysadmin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings#audit');

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.getByText('Read only. Entries can’t be edited or deleted.')).toBeVisible();

  await settle(page);
  await capture(page, 'settings-audit');
});

test('settings screen — cost view pane', async ({ page }) => {
  await signIn(page, 'sysadmin@testcompany.com', 'YourPassword123!');
  await page.goto('/settings#cost');

  await expect(
    page.getByRole('heading', { level: 1, name: 'Settings' }),
  ).toBeVisible();
  await expect(page.getByText('Monthly budget')).toBeVisible();

  await settle(page);
  await capture(page, 'settings-cost');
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
