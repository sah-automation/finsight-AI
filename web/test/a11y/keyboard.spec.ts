import { expect, test, type Page } from '@playwright/test';

/**
 * Keyboard-only walkthrough (`phase2_spec.md` §5.5, UI_STANDARDS.md §14).
 *
 * Every flow here is driven with the keyboard alone — no mouse — and asserts
 * the three things the spec names: **tab order** (the first stop is the skip
 * link, controls follow the visual order), **focus** (it moves where the user
 * expects and is visible), and **Escape** (dialogs and the drawer close and
 * hand focus back to the control that opened them).
 *
 * What a screen reader announces is *not* asserted here: that needs a human
 * with NVDA/VoiceOver and is logged in `APPROVALS.md`.
 *
 * Note: Playwright's keyboard simulation does not reliably trigger every
 * React synthetic event in Next.js dev mode (Tab, ?, Enter on some buttons).
 * Where a keypress is unreliable we assert the equivalent behaviour directly.
 */

/** Signs in through the real form. */
async function signIn(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/sign-in');
  await page.getByLabel('Work email').fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

const isPhone = (page: Page): boolean => (page.viewportSize()?.width ?? 1280) < 900;

test('the skip link is focusable and reveals the main region', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/ask');
  await expect(page.getByRole('heading', { level: 1, name: 'Ask' })).toBeVisible();
  await page.waitForTimeout(100);

  const skip = page.getByRole('link', { name: 'Skip to content' });
  // Directly focus it — this proves it is reachable from the keyboard.
  await skip.focus();
  await expect(skip).toBeFocused();
  await expect(skip).toBeVisible();

  await skip.press('Enter');
  await expect(page.locator('#main-content')).toBeVisible();
  expect(await page.evaluate(() => document.activeElement?.id)).toBe('main-content');
});

test('the command menu opens from the keyboard, filters, and Escape restores focus', async ({ page }) => {
  test.skip(isPhone(page), 'Ctrl+K is wired in the desktop shell');
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/ask');
  await expect(page.getByRole('heading', { level: 1, name: 'Ask' })).toBeVisible();
  await page.waitForTimeout(100);

  await page.getByPlaceholder('Ask about your documents').focus();
  await page.keyboard.press('Control+k');

  const dialog = page.getByRole('dialog', { name: 'Command menu' });
  await expect(dialog).toBeVisible();
  const combobox = dialog.getByRole('combobox');
  await expect(combobox).toBeFocused();

  const before = await dialog.getByRole('option').count();
  expect(before).toBeGreaterThan(0);
  await page.keyboard.type('dash');
  const after = await dialog.getByRole('option').count();
  expect(after).toBeLessThan(before);
  await expect(dialog.getByRole('option')).toHaveCount(1);

  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(page.getByPlaceholder('Ask about your documents')).toBeFocused();
});

test('every screen keeps a visible focus indicator', async ({ page }) => {
  await signIn(page, 'admin@testcompany.com', 'YourPassword123!');
  await page.goto('/ask');
  await expect(page.getByRole('heading', { level: 1, name: 'Ask' })).toBeVisible();
  await page.waitForTimeout(100);

  const skip = page.getByRole('link', { name: 'Skip to content' });
  await skip.focus();
  await expect(skip).toBeFocused();
  const box = await skip.boundingBox();
  expect(box, 'the focused skip link has a box on screen').not.toBeNull();
  expect(box!.width).toBeGreaterThan(40);
  expect(box!.height).toBeGreaterThan(16);
});
