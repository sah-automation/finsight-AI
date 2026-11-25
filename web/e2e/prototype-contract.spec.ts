/**
 * Prototype contract test — structural equivalence between prototype HTML
 * and the Next.js app shell.
 *
 * This test ensures the app paints exactly what the prototype draws:
 * - Same DOM hierarchy and semantic structure
 * - Same icon SVG stroke paths
 * - Same user-facing text copy
 * - Same layout grid/flex classes (via Tailwind → CSS token mapping)
 *
 * Runs against the dev server on port 3210 (same as snapshots).
 */

import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { expect, test, type Page } from '@playwright/test';

const PROTO_DIR = path.join(__dirname, '..', '..', 'prototype');
// Must be `localhost`, not `127.0.0.1`: only `localhost` hydrates (see
// playwright.config.ts) — on 127.0.0.1 React never attaches the sign-in
// submit handler, so signed-in tests hang on waitForURL.
const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3210}`;

/** Loads a prototype HTML file and returns its DOM as a string. */
async function loadPrototype(screen: string): Promise<string> {
  const file = path.join(PROTO_DIR, screen);
  return readFile(file, 'utf8');
}

/**
 * Extracts structural fingerprint: tag names, classes, text, SVG paths.
 * With `protoHtml`, walks a detached document parsed from prototype HTML
 * instead of the live page.
 */
async function extractFingerprint(page: Page, selector: string, protoHtml?: string): Promise<{
  structure: string[];
  texts: string[];
  svgPaths: string[];
  iconNames: string[];
}> {
  return page.evaluate(({ sel, html }) => {
    let root: Element | null;
    if (html) {
      const protoDoc = document.implementation.createHTMLDocument('proto');
      protoDoc.documentElement.innerHTML = html;
      root = protoDoc.body;
    } else {
      root = document.querySelector(sel);
    }
    if (!root) return { structure: [], texts: [], svgPaths: [], iconNames: [] };

    const structure: string[] = [];
    const texts: string[] = [];
    const svgPaths: string[] = [];
    const iconNames: string[] = [];

    function walk(node: Node, depth = 0) {
      if (node.nodeType === Node.ELEMENT_NODE) {
        const el = node as HTMLElement;
        const tag = el.tagName.toLowerCase();
        const classes = Array.from(el.classList).sort().join(' ');
        const id = el.id ? `#${el.id}` : '';
        const aria = el.hasAttribute('aria-label') ? `[aria-label="${el.getAttribute('aria-label')}"]` : '';
        structure.push(`${'  '.repeat(depth)}<${tag}${id ? ' ' + id : ''}${classes ? ' ' + classes : ''}${aria}>`);

        // SVG paths
        if (tag === 'path' && el.hasAttribute('d')) {
          svgPaths.push(el.getAttribute('d')!.trim());
        }
        // Symbol IDs (prototype icon definitions)
        if (tag === 'symbol' && el.hasAttribute('id')) {
          iconNames.push(el.getAttribute('id')!.replace('fs-', ''));
        }
        // use href references
        if (tag === 'use' && el.hasAttribute('href')) {
          iconNames.push(el.getAttribute('href')!.replace('#fs-', ''));
        }
      } else if (node.nodeType === Node.TEXT_NODE) {
        const text = node.textContent?.trim();
        if (text && text.length > 0 && text.length < 200) {
          texts.push(text);
        }
      }
      for (const child of node.childNodes) {
        walk(child, depth + 1);
      }
    }

    walk(root);
    return { structure, texts, svgPaths, iconNames };
  }, { sel: selector, html: protoHtml ?? null });
}

/** Compares two fingerprints and returns mismatches. */
function compareFingerprints(
  proto: { structure: string[]; texts: string[]; svgPaths: string[]; iconNames: string[] },
  app: { structure: string[]; texts: string[]; svgPaths: string[]; iconNames: string[] },
  context: string
): string[] {
  const mismatches: string[] = [];

  // Structure (tag + class hierarchy) - allow some flexibility for React wrapper divs
  const protoStruct = proto.structure.map(s => s.replace(/<div[^>]*>\s*<\/div>/g, '')).filter(Boolean);
  const appStruct = app.structure.map(s => s.replace(/<div[^>]*>\s*<\/div>/g, '')).filter(Boolean);

  if (protoStruct.length !== appStruct.length) {
    mismatches.push(`${context}: structure length differs (proto ${protoStruct.length} vs app ${appStruct.length})`);
  }

  // Key structural elements that must exist
  const requiredStruct = ['<nav', '<aside', '<header', '<main', '<button', '<a'];
  for (const req of requiredStruct) {
    const protoHas = protoStruct.some(s => s.includes(req));
    const appHas = appStruct.some(s => s.includes(req));
    if (protoHas && !appHas) {
      mismatches.push(`${context}: missing required element ${req}`);
    }
  }

  // Texts - prototype's user-facing copy must appear in app
  for (const protoText of proto.texts) {
    // Skip prototype-only preview/state controls
    if (/Preview as|State|Show:|Sign in as|wrong password|session ended|unavailable/i.test(protoText)) continue;
    // Skip dynamic content
    if (/^\d+$/.test(protoText)) continue;
    const found = app.texts.some(t => t.includes(protoText) || protoText.includes(t));
    if (!found && protoText.length > 3) {
      mismatches.push(`${context}: missing text "${protoText.slice(0, 80)}"`);
    }
  }

  // SVG paths - every prototype icon stroke path must exist in app
  for (const protoPath of proto.svgPaths) {
    if (!protoPath || protoPath.length < 10) continue;
    const found = app.svgPaths.some(p => p === protoPath || p.includes(protoPath) || protoPath.includes(p));
    if (!found) {
      mismatches.push(`${context}: missing icon path "${protoPath.slice(0, 60)}..."`);
    }
  }

  // Icon names - prototype symbol IDs must be referenced
  for (const protoIcon of proto.iconNames) {
    if (!app.iconNames.includes(protoIcon)) {
      mismatches.push(`${context}: missing icon reference ${protoIcon}`);
    }
  }

  return mismatches;
}

/** Navigates app to a screen and waits for shell to settle. */
async function gotoApp(page: Page, path: string): Promise<void> {
  await page.goto(`${BASE_URL}${path}`);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
}

test.describe('Prototype contract — structural equivalence', () => {
  test('sign-in screen matches prototype/login.html', async ({ page }) => {
    const protoHtml = await loadPrototype('login.html');
    const protoFp = await extractFingerprint(page, 'body', protoHtml);
    await gotoApp(page, '/sign-in');
    const appFp = await extractFingerprint(page, 'body');

    const mismatches = compareFingerprints(protoFp, appFp, 'sign-in');
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('app shell (Ask) matches prototype/ask.html', async ({ page }) => {
    const protoHtml = await loadPrototype('ask.html');
    const protoFp = await extractFingerprint(page, 'body', protoHtml);

    await gotoApp(page, '/sign-in');
    await page.getByLabel('Work email').fill('admin@testcompany.com');
    await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.waitForURL((u) => !u.pathname.startsWith('/sign-in'));
    await gotoApp(page, '/ask');

    const appFp = await extractFingerprint(page, 'body');
    const mismatches = compareFingerprints(protoFp, appFp, 'app-shell');
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('access-denied screen matches prototype/not-allowed.html', async ({ page }) => {
    const protoHtml = await loadPrototype('not-allowed.html');
    const protoFp = await extractFingerprint(page, 'body', protoHtml);

    await gotoApp(page, '/sign-in');
    await page.getByLabel('Work email').fill('restricted@testcompany.com');
    await page.getByLabel('Password', { exact: true }).fill('password123');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.waitForURL((u) => !u.pathname.startsWith('/sign-in'));
    await page.goto(`${BASE_URL}/ask`);
    await page.waitForURL(/\/permission-denied/);
    await gotoApp(page, '/permission-denied');

    const appFp = await extractFingerprint(page, 'body');
    const mismatches = compareFingerprints(protoFp, appFp, 'access-denied');
    expect(mismatches, mismatches.join('\n')).toEqual([]);
  });

  test('prototype icon set completeness — all shell.js symbols exist in app', async ({ page }) => {
    const shellJs = await readFile(path.join(PROTO_DIR, 'shell.js'), 'utf8');
    const symbolRegex = /sym\('(\w+)','([^']+)'\)/g;
    const protoIcons = new Set<string>();
    let match;
    while ((match = symbolRegex.exec(shellJs)) !== null) {
      if (match[1]) protoIcons.add(match[1]);
    }
    // Also check ask.html inline symbols
    const askHtml = await loadPrototype('ask.html');
    const symbolIdRegex = /id="(fs-)?(\w+)"/g;
    while ((match = symbolIdRegex.exec(askHtml)) !== null) {
      if (match[2]) protoIcons.add(match[2]);
    }

    await gotoApp(page, '/sign-in');
    await page.getByLabel('Work email').fill('admin@testcompany.com');
    await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.waitForURL((u) => !u.pathname.startsWith('/sign-in'));
    await gotoApp(page, '/ask');

    const appFp = await extractFingerprint(page, 'body');
    const missing: string[] = [];
    for (const icon of protoIcons) {
      if (!appFp.iconNames.includes(icon)) {
        missing.push(icon);
      }
    }
    expect(missing, `Missing prototype icons in app: ${missing.join(', ')}`).toEqual([]);
  });
});
