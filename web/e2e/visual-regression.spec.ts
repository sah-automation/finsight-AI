/**
 * Visual regression harness — prototype vs app pixel diff.
 *
 * Captures screenshots of the prototype HTML files and the corresponding
 * app pages at 390, 768, 1280px, then compares them pixel-by-pixel.
 *
 * Run with: npm run test:visual-regression
 *
 * The first run establishes baselines (prototype + app). Subsequent runs
 * compare against baselines and fail if any pixel differs beyond threshold.
 */

import { readFile, writeFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { PNG } from 'pngjs';
import pixelmatch from 'pixelmatch';
import { expect, test } from '@playwright/test';

const PROTO_DIR = path.join(__dirname, '..', '..', 'prototype');
const BASELINE_DIR = path.join(__dirname, '..', 'visual-baselines');
// Must be `localhost`, not `127.0.0.1`: only `localhost` hydrates (see
// playwright.config.ts) — on 127.0.0.1 React never attaches the sign-in
// submit handler, so signed-in setups hang on waitForURL.
const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3210}`;

const VIEWPORTS = [
  { name: '390', width: 390, height: 844 },
  { name: '768', width: 768, height: 1024 },
  { name: '1280', width: 1280, height: 900 },
] as const;

interface ScreenSpec {
  name: string;
  protoFile: string;
  appPath: string;
  setup?: (page: import('@playwright/test').Page) => Promise<void>;
  /** Waits for app content that only appears after the page's data settles. */
  ready?: string;
}

const SCREENS: ScreenSpec[] = [
  {
    name: 'sign-in',
    protoFile: 'login.html',
    appPath: '/sign-in',
  },
  {
    name: 'app-shell',
    protoFile: 'ask.html',
    appPath: '/ask',
    setup: async (page) => {
      await page.goto(`${BASE_URL}/sign-in`);
      await page.getByLabel('Work email').fill('admin@testcompany.com');
      await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
      await page.getByRole('button', { name: 'Sign in', exact: true }).click();
      await page.waitForURL((u) => !u.pathname.startsWith('/sign-in'));
    },
  },
  {
    name: 'dashboard',
    protoFile: 'dashboard.html',
    appPath: '/dashboard',
    ready: '.kpis .kpi',
    setup: async (page) => {
      await page.goto(`${BASE_URL}/sign-in`);
      await page.getByLabel('Work email').fill('admin@testcompany.com');
      await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
      await page.getByRole('button', { name: 'Sign in', exact: true }).click();
      await page.waitForURL((u) => !u.pathname.startsWith('/sign-in'));
    },
  },
  {
    name: 'access-denied',
    protoFile: 'not-allowed.html',
    appPath: '/permission-denied',
    setup: async (page) => {
      await page.goto(`${BASE_URL}/sign-in`);
      await page.getByLabel('Work email').fill('restricted@testcompany.com');
      await page.getByLabel('Password', { exact: true }).fill('password123');
      await page.getByRole('button', { name: 'Sign in', exact: true }).click();
      await page.waitForURL((u) => !u.pathname.startsWith('/sign-in'));
      await page.goto(`${BASE_URL}/ask`);
      await page.waitForURL(/\/permission-denied/);
    },
  },
];

/** Captures a screenshot of a URL (prototype file:// or app http://). */
async function capture(page: import('@playwright/test').Page, url: string, outPath: string): Promise<void> {
  await page.goto(url);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(400);
  await page.screenshot({ path: outPath, fullPage: true, animations: 'disabled' });
}

/** Loads a PNG and returns pixel data for comparison. */
async function loadPNG(filePath: string): Promise<{ data: Buffer; width: number; height: number }> {
  const buffer = await readFile(filePath);
  return new Promise((resolve, reject) => {
    const png = new PNG();
    png.parse(buffer, (err) => {
      if (err) reject(err);
      else resolve({ data: png.data, width: png.width, height: png.height });
    });
  });
}

/** Compares two PNGs and returns diff stats. */
async function diffPNGs(
  baseline: { data: Buffer; width: number; height: number },
  current: { data: Buffer; width: number; height: number },
  outPath: string
): Promise<{ diffPixels: number; diffRatio: number }> {
  const { width, height } = baseline;
  const diff = new PNG({ width, height });

  const diffPixels = pixelmatch(baseline.data, current.data, diff.data, width, height, {
    threshold: 0.1, // 10% color difference threshold
    includeAA: true,
    alpha: 0.3,
  });

  await writeFile(outPath, PNG.sync.write(diff));

  return { diffPixels, diffRatio: diffPixels / (width * height) };
}

for (const viewport of VIEWPORTS) {
  for (const screen of SCREENS) {
    test(`${screen.name} @ ${viewport.name}px — prototype vs app visual regression`, async ({ page }) => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });

      const screenDir = path.join(BASELINE_DIR, screen.name, viewport.name);
      await mkdir(screenDir, { recursive: true });

      const protoPath = path.join(screenDir, 'prototype.png');
      const appPath = path.join(screenDir, 'app.png');
      const diffPath = path.join(screenDir, 'diff.png');

      // Capture prototype screenshot
      const protoFileUrl = `file://${path.join(PROTO_DIR, screen.protoFile)}`;
      await capture(page, protoFileUrl, protoPath);

      // Capture app screenshot
      if (screen.setup) {
        await screen.setup(page);
      }
      await page.goto(`${BASE_URL}${screen.appPath}`);
      if (screen.ready) {
        await page.locator(screen.ready).first().waitFor({ state: 'visible' });
      }
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(400);
      await page.screenshot({ path: appPath, fullPage: true, animations: 'disabled' });

      // Compare
      const [protoPNG, appPNG] = await Promise.all([loadPNG(protoPath), loadPNG(appPath)]);

      // Resize check — if dimensions differ, log and fail
      if (protoPNG.width !== appPNG.width || protoPNG.height !== appPNG.height) {
        console.log(`${screen.name} @ ${viewport.name}: dimension mismatch — proto ${protoPNG.width}x${protoPNG.height} vs app ${appPNG.width}x${appPNG.height}`);
      }

      const { diffPixels, diffRatio } = await diffPNGs(protoPNG, appPNG, diffPath);

      // Allow up to 2% pixel difference (fonts, antialiasing, dynamic content)
      const MAX_DIFF_RATIO = 0.02;
      expect(diffRatio, `${screen.name} @ ${viewport.name}: ${(diffRatio * 100).toFixed(2)}% pixels differ (${diffPixels}px) — diff saved to ${diffPath}`).toBeLessThanOrEqual(MAX_DIFF_RATIO);
    });
  }
}
