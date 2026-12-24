import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

/**
 * Real-browser source-viewer gate: the close button must stay visible,
 * unclipped and inside the viewport at both 390px and 1280px, with zero
 * serious/critical axe violations.
 */

const BLOCKING = new Set(['serious', 'critical']);

async function signIn(page: Page): Promise<void> {
  await page.goto('/sign-in');
  await page.getByLabel('Work email').fill('admin@testcompany.com');
  await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

const SOURCE_RESPONSE = {
  schema_version: 1,
  status: 'available',
  document_id: 'doc-1',
  document_title: 'Test Document',
  document_version: 'v2',
  version_number: 2,
  page_number: null,
  page_count: null,
  sheet_name: null,
  category: 'Budget',
  period: '2025-Q1',
  document_status: 'final',
  needs_review: true,
  newer_version_available: true,
  newer_version_id: 'v3',
  original_available: true,
  citation_locator: null,
  blocks: [
    { block_type: 'paragraph', text: 'The quick brown fox jumps over the lazy dog.', start_char: 0, end_char: 44 },
    { block_type: 'table', table_id: 'table-1', start_char: null, end_char: null },
  ],
  tables: [
    {
      table_id: 'table-1',
      headers: ['Column A', 'Column B'],
      rows: [['Row 1 Col A', 'Row 1 Col B']],
      column_types: ['text', 'text'],
      notes: [],
      units: null,
      currency: null,
      needs_review: false,
      needs_review_reason: null,
      row_offset: 0,
      total_rows: 1,
      rows_truncated: false,
      page_number: null,
      page_count: null,
      sheet_name: '2. Pricing',
    },
  ],
  highlight: null,
};

test('source viewer close button is visible, unclipped and axe-clean', async ({ page }) => {
  await signIn(page);

  await page.route('**/api/backend/ask', async (route) => {
    const frames = [
      `event: citation\ndata: ${JSON.stringify({ citation_id: 'c1', document_id: 'doc-1', document_title: 'Test Document', document_version: 'v2' })}\n\n`,
      `event: citation\ndata: ${JSON.stringify({ citation_id: 'c2', document_id: 'doc-1', document_title: 'Test Document', document_version: 'v2' })}\n\n`,
      'event: delta\ndata: {"delta":"Answer with two sources."}\n\n',
      'event: complete\ndata: {}\n\n',
    ];
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: frames.join(''),
    });
  });

  await page.route('**/api/backend/documents/**/source', async (route) => {
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(SOURCE_RESPONSE) });
  });

  await page.goto('/ask');
  await page.getByRole('textbox').first().fill('What is the price?');
  await page.getByRole('button', { name: /ask|send/i }).first().click();
  await expect(page.getByRole('button', { name: 'Source 1: Test Document' })).toBeVisible();
  await page.getByRole('button', { name: 'Source 1: Test Document' }).click();

  const viewer = page.getByTestId('shared-source-viewer');
  await expect(viewer).toBeVisible();
  const close = viewer.getByRole('button', { name: 'Close' });
  await expect(close).toBeVisible();
  await expect(close).toHaveCSS('flex-shrink', '0');

  const box = await close.boundingBox();
  const viewport = page.viewportSize()!;
  expect(box).not.toBeNull();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.y).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width);
  expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height);
  expect(box!.width).toBeGreaterThanOrEqual(32);
  expect(box!.height).toBeGreaterThanOrEqual(32);

  expect(await viewer.getByText('Source 1 of 2').count()).toBe(2);
  await expect(viewer.getByRole('heading', { name: '2. Pricing' })).toBeVisible();

  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations
    .filter((violation) => BLOCKING.has(violation.impact ?? ''))
    .map((violation) => `${violation.impact}: ${violation.id} — ${violation.help} [${violation.nodes.map((node) => node.target.join(' ')).join(', ')}]`);
  expect(blocking, 'axe must report zero serious or critical violations').toEqual([]);
});
