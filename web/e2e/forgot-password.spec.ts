/**
 * Forgot-password flow, end to end against the dev server.
 *
 * The dev server runs the mock identity provider: it sends no mail and
 * accepts one fixed reset code, so the walk uses that code directly. The
 * provider answers an expired code or a rejected password only through the
 * BFF response, so those two cases stub the confirm endpoint.
 */

import { expect, test, type Page } from '@playwright/test';

const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3210}`;
/** The only reset code the development mock provider accepts. */
const RESET_CODE = '123456';
const NEW_PASSWORD = 'ResetPass123!';  // pragma: allowlist secret

async function gotoSignIn(page: Page): Promise<void> {
  await page.goto(`${BASE_URL}/sign-in`);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
}

/** Opens the inline flow and asks for a reset code. */
async function requestResetCode(page: Page, email: string): Promise<void> {
  await page.getByRole('link', { name: 'Forgot password?' }).click();
  await expect(page.getByRole('heading', { name: 'Reset your password' })).toBeVisible();
  await page.getByLabel('Work email').fill(email);
  await page.getByRole('button', { name: 'Send reset code' }).click();
  await expect(page.getByText(/reset code has been sent/i)).toBeVisible();
}

/** Fills the code and the new password on the second step. */
async function fillResetForm(page: Page, code: string): Promise<void> {
  await page.getByLabel('Reset code').fill(code);
  await page.getByLabel('New password', { exact: true }).fill(NEW_PASSWORD);
  await page.getByLabel('Confirm new password', { exact: true }).fill(NEW_PASSWORD);
  await page.getByRole('button', { name: 'Reset password' }).click();
}

test.describe('Forgot password', () => {
  test('resets the password and signs the user back in', async ({ page }) => {
    await gotoSignIn(page);
    await requestResetCode(page, 'reset@testcompany.com');
    await fillResetForm(page, RESET_CODE);

    await expect(page.getByText(/password has been reset/i)).toBeVisible();
    await page.getByRole('button', { name: 'Back to sign in' }).click();
    await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible();

    await page.getByLabel('Work email').fill('reset@testcompany.com');
    await page.getByLabel('Password', { exact: true }).fill(NEW_PASSWORD);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
  });

  test('rejects an invalid code and allows a new code to be requested', async ({ page }) => {
    await gotoSignIn(page);
    await requestResetCode(page, 'reset@testcompany.com');
    await fillResetForm(page, '000000');

    await expect(page.getByText(/code is not valid/i)).toBeVisible();
    await page.getByRole('button', { name: 'Request a new code' }).click();
    await expect(page.getByLabel('Reset code')).toBeVisible();
  });

  test('reports an expired code and allows a new code to be requested', async ({ page }) => {
    await page.route('**/api/auth/confirm-forgot-password', (route) =>
      route.fulfill({
        status: 400,
        contentType: 'application/json',
        body: JSON.stringify({ error: 'expired_code' }),
      }),
    );
    await gotoSignIn(page);
    await requestResetCode(page, 'reset@testcompany.com');
    await fillResetForm(page, RESET_CODE);

    await expect(page.getByText(/code has expired/i)).toBeVisible();
    await page.getByRole('button', { name: 'Request a new code' }).click();
    await expect(page.getByLabel('Reset code')).toBeVisible();
  });

  test('reports a password the provider refuses', async ({ page }) => {
    await page.route('**/api/auth/confirm-forgot-password', (route) =>
      route.fulfill({
        status: 400,
        contentType: 'application/json',
        body: JSON.stringify({ error: 'password_policy_violation' }),
      }),
    );
    await gotoSignIn(page);
    await requestResetCode(page, 'reset@testcompany.com');
    await fillResetForm(page, RESET_CODE);

    await expect(page.getByText(/does not meet the requirements/i)).toBeVisible();
  });

  test('answers an unregistered address the same way, so accounts cannot be probed', async ({
    page,
  }) => {
    await gotoSignIn(page);
    await requestResetCode(page, 'nobody@example.com');

    await expect(page.getByText(/reset code has been sent/i)).toBeVisible();
    await expect(page.getByLabel('Reset code')).toBeVisible();
  });
});
