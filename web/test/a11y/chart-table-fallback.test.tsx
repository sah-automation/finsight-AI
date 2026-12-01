import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ChartsScreen } from '@/app/(app)/charts/charts-client';
import { TrendsSection } from '@/app/(app)/dashboard/trend-card';
import { messages } from '@/lib/messages';

/**
 * Chart table fallback gate (phase2_spec §5.5): the table under every chart
 * must carry the **real data** the figure draws — the same numbers, units and
 * periods a screen reader hears from the chart's spoken label — so switching
 * from Chart to Table (or arriving with a screen reader) never changes the
 * figures.
 *
 * The Charts screen runs in its demo mode (no `chart_id` in the URL), which
 * feeds the figure from the seeded sample series the same way the snapshot
 * harness does; the dashboard trends render the same shared figure components.
 */

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/charts',
  useSearchParams: () => new URLSearchParams(),
}));

const USER = {
  company_id: 'company-1',
  company_name: 'Northwind Traders Ltd',
  company_display_name: 'Northwind Traders Ltd',
  user_id: 'user-1',
  role: 'corporate_finance_planners',
  role_id: 'corporate_finance_planners',
  name: 'Asha Kapoor',
  permissions: ['read', 'kpi_view', 'chart_export'],
  category_permissions: {},
} as never;

const PERMISSIONS = ['read', 'kpi_view', 'chart_export'];

/** Everything the chart says out loud: spoken label, point titles, tick labels. */
function chartSpeech(chart: Element): string {
  const parts = [
    chart.getAttribute('aria-label') ?? '',
    ...[...chart.querySelectorAll('title')].map((node) => node.textContent ?? ''),
    ...[...chart.querySelectorAll('text')].map((node) => node.textContent ?? ''),
  ];
  return parts.join(' \n ');
}

/** Every cell of the figure's fallback table, row by row. */
function tableRows(table: Element): string[][] {
  return [...table.querySelectorAll('tbody tr')].map((row) =>
    [...row.querySelectorAll('td')].map((cell) => cell.textContent?.trim() ?? ''),
  );
}

function figureTable(container: HTMLElement): Element {
  const table = container.querySelector('figure table');
  if (!table) throw new Error('the figure has no fallback table');
  return table;
}

function figureChart(container: HTMLElement): Element {
  const chart = container.querySelector('figure svg[role="img"]');
  if (!chart) throw new Error('the figure has no chart');
  return chart;
}

beforeEach(() => {
  // No backend: the screen falls back to the seeded sample series.
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      throw new Error('backend unavailable');
    }),
  );
});

describe('chart table fallback carries the chart’s real data', () => {
  it('dashboard trends: numbers, units and periods match the spoken label', () => {
    const { container } = render(<TrendsSection periodIndex={7} range={4} />);

    const charts = [...container.querySelectorAll('figure svg[role="img"]')];
    const tables = [...container.querySelectorAll('figure table')];
    expect(charts).toHaveLength(2);
    expect(tables).toHaveLength(2);

    charts.forEach((chart, index) => {
      const speech = chart.getAttribute('aria-label') ?? '';
      const table = tables[index] as Element;
      const header = [...table.querySelectorAll('th')].map(
        (cell) => cell.textContent?.trim() ?? '',
      );
      const rows = tableRows(table);

      // Units: the chart speaks them in its label (the revenue figure) and the
      // figure prints them in its subtitle, which stays visible in both views.
      const figure = table.closest('figure') as HTMLElement;
      const subtitle = figure.querySelector('.fh span')?.textContent ?? '';
      expect(subtitle).toMatch(/USD thousands|Percent of revenue/);
      expect(speech).toMatch(/Line chart of (revenue, USD thousands|gross margin)/);

      // Every period and value the table prints is spoken by the chart …
      for (const [period, value] of rows) {
        expect(speech, `chart never mentions ${period}`).toContain(period);
        expect(speech, `chart never mentions ${value}`).toContain(value);
      }
      // … and the table header names the value column the chart speaks.
      expect(header[0]).toBe('Quarter');
      expect(header[1]).toBeTruthy();
      expect(rows).toHaveLength(4);
    });
  });

  it('trend line: every spoken period and value is a table cell', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <ChartsScreen user={USER} permissions={PERMISSIONS} />,
    );

    const chart = figureChart(container);
    const speech = chartSpeech(chart);
    const card = chart.closest('figure') as HTMLElement;
    // The figure header names the chart; the spoken label repeats its story.
    expect(within(card).getByText(messages.charts.trendTitle('Revenue'))).toBeInTheDocument();
    expect(speech).toContain('Revenue went from');

    // Switch to the table view the way a keyboard user would.
    await user.click(within(card).getByRole('button', { name: messages.charts.table }));

    const rows = tableRows(figureTable(container));
    expect(rows).toHaveLength(4);
    expect(rows[0]?.[0]).toBe('Q4 2025');
    expect(rows.at(-1)?.[0]).toBe('Q3 2026');

    for (const [period, value] of rows) {
      // The period the table prints is the period the chart reads out …
      expect(speech, `chart never mentions ${period}`).toContain(period);
      // … and the value keeps its formatting in both.
      expect(speech, `chart never mentions ${value}`).toContain(value);
    }

    // The chart's headline sentence (first → last) matches the table ends.
    expect(speech).toContain(
      messages.charts.trendSummary(
        'Revenue',
        rows[0]?.[1] ?? '',
        rows[0]?.[0] ?? '',
        rows.at(-1)?.[1] ?? '',
        rows.at(-1)?.[0] ?? '',
      ),
    );
    // The unit is printed on the figure itself, in both views.
    expect(within(card).getByText('USD thousands')).toBeInTheDocument();
  });

  it('comparison bar: the spoken list of periods and values equals the table', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <ChartsScreen user={USER} permissions={PERMISSIONS} />,
    );

    await user.click(screen.getByRole('radio', { name: messages.charts.comparison }));

    const chart = figureChart(container);
    const speech = chartSpeech(chart);
    const rows = tableRows(figureTable(container));

    expect(rows.length).toBeGreaterThanOrEqual(2);
    const spokenPeriods = rows.map((row) => row[0] ?? '');
    const spokenValues = rows.map((row) => row[1] ?? '');

    // The comparison summary reads every period and every value aloud …
    expect(speech).toContain(
      messages.charts.comparisonSummary('Revenue', spokenPeriods, spokenValues),
    );
    // … and each one is a table cell.
    for (const [period, value] of rows) {
      expect(speech, `chart never mentions ${period}`).toContain(period);
      expect(speech, `chart never mentions ${value}`).toContain(value);
    }
  });

  it('breakdown bar: each spoken item and share is a table row', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <ChartsScreen user={USER} permissions={PERMISSIONS} />,
    );

    await user.click(screen.getByRole('radio', { name: messages.charts.breakdown }));

    const chart = figureChart(container);
    const speech = chartSpeech(chart);
    const rows = tableRows(figureTable(container));

    expect(rows.length).toBeGreaterThanOrEqual(2);
    for (const [item, value, share] of rows) {
      expect(speech, `chart never mentions ${item}`).toContain(item);
      expect(speech, `chart never mentions ${value}`).toContain(value);
      if (share) expect(speech, `chart never mentions ${share}`).toContain(share);
    }

    // The table header names the units the values are printed in.
    const headers = [...figureTable(container).querySelectorAll('th')].map(
      (cell) => cell.textContent?.trim() ?? '',
    );
    expect(headers).toContain('USD thousands');
    expect(headers).toContain('Share');
  });

  it('the guarded comparison state (fewer than two periods) keeps its message', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <ChartsScreen user={USER} permissions={PERMISSIONS} />,
    );

    await user.click(screen.getByRole('radio', { name: messages.charts.comparison }));
    // Deselect one of the two selected periods → the guard message shows.
    const checkboxes = screen.getAllByRole('checkbox');
    await user.click(checkboxes[0] as HTMLElement);

    expect(screen.getByText(messages.charts.chooseAtLeastTwo)).toBeInTheDocument();
    expect(container.querySelector('figure')).not.toBeNull();
  });
});
