import { defineConfig } from '@playwright/test';

/**
 * Accessibility gate harness (`phase2_spec.md` §5.5, UI_STANDARDS.md §18).
 *
 * Runs the specs under `test/a11y/` — axe (`@axe-core/playwright`) on every
 * screen plus the keyboard-only walkthrough — against the same dev-server mocks
 * the snapshot harness uses, at phone (390) and desktop (1280) widths. A new
 * serious or critical axe violation fails the build.
 *
 * Separate from `playwright.config.ts` so re-capturing snapshots never runs the
 * a11y gate and vice versa. Run with `npm run test:a11y`.
 */
const PORT = Number(process.env.A11Y_PORT ?? 3211);
// Must be `localhost`, not `127.0.0.1`: only `localhost` hydrates in dev
// (see playwright.config.ts).
const baseURL = `http://localhost:${PORT}`;

export default defineConfig({
  testDir: './test/a11y',
  testMatch: '**/*.spec.ts',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: [['list']],
  use: {
    baseURL,
    channel: 'chrome',
    navigationTimeout: 60_000,
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: '390', use: { viewport: { width: 390, height: 844 } } },
    { name: '1280', use: { viewport: { width: 1280, height: 900 } } },
  ],
  webServer: {
    command: `npm run dev -- -p ${PORT} -H 127.0.0.1`,
    url: baseURL,
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
    env: {
      NODE_ENV: 'development',
      SESSION_STORE: 'memory',
      SESSION_COOKIE_SECURE: 'false',
      BACKEND_API_URL: 'http://127.0.0.1:8000',
      BACKEND_REQUEST_TIMEOUT_MS: '10000',
      COGNITO_REGION: 'us-east-1',
      COGNITO_USER_POOL_ID: 'us-east-1_a11y',
      COGNITO_CLIENT_ID: 'a11yclient',
      AWS_REGION: 'us-east-1',
    },
  },
});
