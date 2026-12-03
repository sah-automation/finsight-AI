/**
 * Charts screen parity — `web/src/app/(app)/charts` vs `prototype/charts.html`.
 *
 * The prototype is the binding visual source (phase2_spec §5): the builder
 * panel, its type-dependent fields, and the figure card drawn from the sample
 * series must all be present and visible. This spec is the feedback loop for
 * that screen — it goes red when the builder is hidden, when a field group is
 * missing, or when the output card stops matching the prototype's copy.
 *
 * Runs against the dev server on port 3210 (same harness as snapshots).
 */

import { expect, test, type Page } from '@playwright/test';

const BASE_URL = `http://localhost:${process.env.SNAPSHOT_PORT ?? 3210}`;

async function signIn(page: Page): Promise<void> {
  await page.goto(`${BASE_URL}/sign-in`);
  await page.getByLabel('Work email').fill('admin@testcompany.com');
  await page.getByLabel('Password', { exact: true }).fill('YourPassword123!');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL((url) => !url.pathname.startsWith('/sign-in'));
}

/** Waits for the builder panel to be painted and visible. */
async function gotoCharts(page: Page): Promise<void> {
  await page.goto(`${BASE_URL}/charts`);
  await expect(
    page.getByRole('heading', { level: 1, name: 'Charts' }),
  ).toBeVisible();
  await expect(
    page.getByRole('radiogroup', { name: 'Chart type' }),
  ).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  // Let React StrictMode's double-mount on initial render settle so assertions
  // run against the stable painted tree, not a transient mount flux.
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(300);
}

test.describe('Charts screen parity with prototype/charts.html', () => {
  test('page bar and builder panel render like the prototype', async ({ page }) => {
    await signIn(page);
    await gotoCharts(page);

    await expect(
      page.getByText(
        'Build a chart from your documents, then save it as an image or PDF. Sample data.',
      ),
    ).toBeVisible();

    // The builder panel must be painted: a hidden `display:none` panel is the
    // regression this spec exists to catch.
    const builder = page.locator('form').filter({ hasText: 'Build a chart' });
    await expect(builder).toBeVisible();
    await expect(builder.getByRole('heading', { name: 'Build a chart' })).toBeVisible();

    // Chart type: a real radio group, Trend selected, all three labels shown.
    const types = page.getByRole('radiogroup', { name: 'Chart type' });
    await expect(types.getByRole('radio', { name: 'Trend' })).toBeChecked();
    await expect(types.getByRole('radio', { name: 'Comparison' })).toBeVisible();
    await expect(types.getByRole('radio', { name: 'Breakdown' })).toBeVisible();

    // Trend shows Metric and Time range; the other two field groups are hidden.
    await expect(page.getByLabel('Metric')).toBeVisible();
    await expect(page.getByLabel('Time range')).toBeVisible();
    await expect(page.getByText('Choose 2 to 4 periods.')).toBeHidden();
    await expect(page.getByText('Breakdown of', { exact: true })).toBeHidden();
    await expect(
      page.locator('form select').filter({ hasText: 'Q3 2026' }),
    ).toBeHidden();

    // Prototype metric list, defaulting to the first entry.
    await expect(page.getByLabel('Metric').locator('option')).toHaveText([
      'Revenue',
      'Gross margin',
      'Net margin',
      'Operating expenses',
      'Cash flow',
      'DSO',
    ]);
    await expect(page.getByLabel('Metric')).toHaveValue('rev');
    await expect(page.getByLabel('Time range')).toHaveValue('4');
  });

  test('default trend output is drawn from the sample series', async ({ page }) => {
    await signIn(page);
    await gotoCharts(page);

    const card = page.locator('figure.fcard');
    await expect(card).toBeVisible();
    await expect(card.getByText('Revenue trend')).toBeVisible();
    await expect(card.getByText('USD thousands')).toBeVisible();

    // The chart is drawn, not promised: an SVG with the prototype's aria contract.
    await expect(card.locator('svg[role="img"]')).toBeVisible();
    await expect(
      card.locator('svg[role="img"]'),
    ).toHaveAttribute(
      'aria-label',
      'Line chart. Revenue went from 4,310.7 in Q4 2025 to 4,820.5 in Q3 2026.',
    );

    // Chart/Table toggle (Chart pressed) plus export where the prototype draws it.
    const toggle = card.getByRole('group', { name: 'Chart or table' });
    await expect(toggle.getByRole('button', { name: 'Chart' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(toggle.getByRole('button', { name: 'Table' })).toHaveAttribute(
      'aria-pressed',
      'false',
    );
    await expect(card.getByRole('button', { name: 'Image' })).toBeVisible();
    await expect(card.getByRole('button', { name: 'PDF' })).toBeVisible();

    // Source caption and the spoken summary sentence under the card.
    await expect(card.getByText('Source: Q3 Management Report, page 12, table 4.')).toBeVisible();
    await expect(
      page.getByText('Revenue went from 4,310.7 in Q4 2025 to 4,820.5 in Q3 2026.'),
    ).toBeVisible();

    // Table fallback matches the chart exactly.
    await toggle.getByRole('button', { name: 'Table' }).click();
    const table = card.locator('table');
    await expect(table).toBeVisible();
    await expect(card.locator('svg[role="img"]')).toBeHidden();
    await expect(table.locator('thead th')).toHaveText(['Quarter', 'Revenue']);
    await expect(table.locator('tbody tr')).toHaveCount(4);
    await expect(
      table.locator('tbody tr').first().locator('td'),
    ).toHaveText(['Q4 2025', '4,310.7']);
    await expect(
      table.locator('tbody tr').last().locator('td'),
    ).toHaveText(['Q3 2026', '4,820.5']);
  });

  test('chart type switch drives the prototype field groups and figure', async ({
    page,
  }) => {
    await signIn(page);
    await gotoCharts(page);

    // --- Comparison -------------------------------------------------------
    // Click the visible label (the input is opacity:0 per the prototype, so
    // Playwright's check() needs force; clicking the label is more robust).
    await page.getByRole('radiogroup', { name: 'Chart type' })
      .getByText('Comparison')
      .click();

    await expect(page.getByLabel('Metric')).toBeVisible();
    await expect(page.getByLabel('Time range')).toBeHidden();
    await expect(page.getByText('Choose 2 to 4 periods.')).toBeVisible();
    await expect(page.getByText('Breakdown of', { exact: true })).toBeHidden();

    const periods = page.locator('.checks label');
    await expect(periods).toHaveCount(4);
    await expect(periods.nth(0)).toContainText('Q3 2026');
    await expect(periods.nth(1)).toContainText('Q2 2026');
    await expect(periods.nth(2)).toContainText('Q1 2026');
    await expect(periods.nth(3)).toContainText('Q3 2025');
    await expect(periods.nth(0).locator('input')).toBeChecked();
    await expect(periods.nth(1).locator('input')).toBeChecked();
    await expect(periods.nth(2).locator('input')).not.toBeChecked();
    await expect(periods.nth(3).locator('input')).not.toBeChecked();

    const card = page.locator('figure.fcard');
    await expect(card.getByText('Revenue, period comparison')).toBeVisible();
    await expect(
      page.getByText('Revenue across Q2 2026, Q3 2026: 4,608.0, 4,820.5.'),
    ).toBeVisible();

    // Fewer than two periods → the prototype's guarded state, not a broken chart.
    await periods.nth(0).locator('input').uncheck({ force: true });
    await periods.nth(1).locator('input').uncheck({ force: true });
    await expect(card.getByText('Choose at least 2 periods to compare.')).toBeVisible();
    await expect(card.getByText('Use the list on the left.')).toBeVisible();
    await expect(card.locator('svg[role="img"]')).toBeHidden();
    await expect(
      page.getByText('Choose at least 2 periods.', { exact: true }),
    ).toBeVisible();

    // --- Breakdown --------------------------------------------------------
    await page.getByRole('radiogroup', { name: 'Chart type' })
      .getByText('Breakdown')
      .click();

    await expect(page.getByLabel('Metric')).toBeHidden();
    await expect(page.getByLabel('Time range')).toBeHidden();
    await expect(page.getByText('Choose 2 to 4 periods.')).toBeHidden();
    await expect(page.getByLabel('Breakdown of')).toBeVisible();
    await expect(page.getByLabel('Breakdown of').locator('option')).toHaveText([
      'Cost of goods sold',
      'Operating expenses',
    ]);
    await expect(page.getByLabel('Period')).toBeVisible();
    await expect(page.getByLabel('Period').locator('option')).toHaveText([
      'Q3 2026',
      'Q2 2026',
    ]);

    await expect(card.getByText('Cost of goods sold breakdown, Q3 2026')).toBeVisible();
    await expect(card.getByText('USD thousands and share of total')).toBeVisible();
    await expect(card.locator('svg[role="img"]')).toBeVisible();
    await expect(card.getByText('Source: Q3 Cost Breakdown, page 3, table 1.')).toBeVisible();
    await expect(
      page.getByText(
        'Cost of goods sold in Q3 2026: Raw materials 1,511.9 (50.4%); Freight and logistics 806.0 (26.9%); Direct labour 680.3 (22.7%).',
      ),
    ).toBeVisible();

    // Table fallback lists item, figure and share.
    await card.getByRole('group', { name: 'Chart or table' })
      .getByRole('button', { name: 'Table' })
      .click();
    const table = card.locator('table');
    await expect(table.locator('thead th')).toHaveText([
      'Item',
      'USD thousands',
      'Share',
    ]);
    await expect(table.locator('tbody tr')).toHaveCount(3);
    await expect(
      table.locator('tbody tr').first().locator('td'),
    ).toHaveText(['Raw materials', '1,511.9', '50.4%']);
  });
});
