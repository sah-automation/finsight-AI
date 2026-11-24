import { defineConfig } from '@playwright/test';

/**
 * Screenshot harness for the approved UI snapshots under `snapshots/`.
 *
 * There is no pixel-diff threshold: each run rewrites the PNGs and a human
 * re-approves them in `snapshots/APPROVALS.md` (ADR-0014). The assertions in
 * `e2e/snapshots.spec.ts` only prove the screen rendered and that the file is a
 * PNG of the requested width.
 *
 * Run with `npm run test:snapshots`. System Google Chrome is used, so no
 * browser download is needed.
 */
const PORT = Number(process.env.SNAPSHOT_PORT ?? 3210);
// Must be `localhost`, not `127.0.0.1`: the dev server serves the page on both,
// but only `localhost` hydrates (the HMR/asset handshake is rejected for
// 127.0.0.1, so React never attaches the sign-in submit handler).
const baseURL = `http://localhost:${PORT}`;

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: [['list']],
  use: {
    baseURL,
    channel: 'chrome',
    navigationTimeout: 60_000,
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: '390', use: { viewport: { width: 390, height: 844 } } },
    { name: '768', use: { viewport: { width: 768, height: 1024 } } },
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
      COGNITO_USER_POOL_ID: 'us-east-1_snapshot',
      COGNITO_CLIENT_ID: 'snapshotclient',
      AWS_REGION: 'us-east-1',
    },
  },
});
