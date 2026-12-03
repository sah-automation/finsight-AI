import { render, screen, within, fireEvent } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { messages } from '@/lib/messages';

import { DashboardScreen } from './dashboard-client';

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

const USER = {
  company_id: 'company-1',
  company_name: 'Northwind Traders Ltd',
  company_display_name: 'Northwind Traders Ltd',
  user_id: 'user-1',
  role: 'corporate_finance_planners',
  role_id: 'corporate_finance_planners',
  name: 'Asha Kapoor',
  permissions: ['read', 'dashboard_view', 'dashboard_edit_layout', 'kpi_view'],
  category_permissions: {},
} as never;

const PERMISSIONS = ['read', 'dashboard_view', 'dashboard_edit_layout', 'kpi_view'];

/** No backend: the dashboard must fall back to the prototype's sample figures. */
function stubFetchWithoutBackend() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => {
      throw new Error('backend unavailable');
    }),
  );
}

/** A live backend that reports "no figures yet" (phase2 §3.5.6). */
function stubFetchWithEmptyBackend() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/kpis')) {
        return new Response(
          JSON.stringify({
            contract_version: 1,
            documents_processing: false,
            actions: { upload: true },
            items: [],
            next_cursor: null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/dashboard/layout')) {
        return new Response(
          JSON.stringify({
            contract_version: 1,
            kpi_codes: [],
            charts: [],
            updated_at: '2026-10-12T00:00:00Z',
            version: 1,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response(JSON.stringify({ charts: {} }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }),
  );
}

beforeEach(() => {
  stubFetchWithoutBackend();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('dashboard screen — prototype/dashboard.html parity', () => {
  it('paints the page bar, controls and stale warning exactly as the prototype does', async () => {
    render(<DashboardScreen user={USER} permissions={PERMISSIONS} />);

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Dashboard' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText('As of Q3 2026. Sample data, last updated 12 Oct 2026.'),
    ).toBeInTheDocument();

    const period = screen.getByLabelText('Period') as HTMLSelectElement;
    expect(period.value).toBe('7');
    expect(
      within(period).getAllByRole('option').map((option) => option.textContent),
    ).toEqual(['Q3 2026', 'Q2 2026', 'Q1 2026']);

    expect(screen.getByText(messages.dashboard.currency)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '4Q' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: '6Q' })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByRole('button', { name: '8Q' })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByText(messages.dashboard.warning)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save layout' })).toBeInTheDocument();
  });

  it('renders the ten sample KPI cards with prototype figures, deltas and sources', async () => {
    render(<DashboardScreen user={USER} permissions={PERMISSIONS} />);

    // KpiCard renders as a button whose accessible name is computed from its
    // visible content (no aria-label — see label-content-name-mismatch).
    // findAllByRole waits for the async sample-data fallback to render.
    const cards = await screen.findAllByRole('button');
    const kpiCards = cards.filter((b) =>
      /Revenue|Gross margin|Net margin|Operating expenses|Cash flow|Burn rate|Runway|DSO|DPO|Budget vs actual/.test(b.textContent ?? ''),
    );
    expect(kpiCards).toHaveLength(10);

    const revenue = kpiCards.find((c) => c.textContent?.includes('Revenue')) as HTMLElement;
    expect(revenue).toBeInTheDocument();
    const revenueBits = within(revenue);
    expect(revenueBits.getByText('Revenue')).toBeInTheDocument();
    expect(revenueBits.getByText('Updating, figures may change')).toBeInTheDocument();
    expect(revenueBits.getByText('4,820.5')).toBeInTheDocument();
    expect(revenueBits.getByText('USD thousands, Q3 2026')).toBeInTheDocument();
    expect(revenueBits.getByText('+4.6%')).toBeInTheDocument();
    expect(revenueBits.getByText('vs Q2 2026')).toBeInTheDocument();
    expect(revenueBits.getByText('1 source')).toBeInTheDocument();

    const grossMargin = kpiCards.find((c) => c.textContent?.includes('Gross margin')) as HTMLElement;
    const grossMarginBits = within(grossMargin);
    expect(grossMarginBits.getByText('Gross margin')).toBeInTheDocument();
    expect(grossMarginBits.getByText('37.8%')).toBeInTheDocument();
    expect(grossMarginBits.getByText('−3.4 pts')).toBeInTheDocument();
    expect(grossMarginBits.getByText('2 sources')).toBeInTheDocument();

    const dso = kpiCards.find((c) => c.textContent?.includes('DSO')) as HTMLElement;
    const dsoBits = within(dso);
    expect(dsoBits.getByText('DSO')).toBeInTheDocument();
    expect(dsoBits.getByText('44')).toBeInTheDocument();
    expect(dsoBits.getByText('+15.8%')).toBeInTheDocument();

    const budgetVsActual = kpiCards.find((c) => c.textContent?.includes('Budget vs actual')) as HTMLElement;
    expect(within(budgetVsActual).getByText('Budget vs actual')).toBeInTheDocument();
    expect(within(budgetVsActual).getByText('96.9%')).toBeInTheDocument();
  });

  it('renders the Trends section as two figure cards with line chart and table fallback', async () => {
    render(<DashboardScreen user={USER} permissions={PERMISSIONS} />);

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Trends' }),
    ).toBeInTheDocument();

    const figures = screen.getAllByRole('figure');
    const revenueFigure = figures.find((f) =>
      within(f).queryAllByText('Revenue').some((el) => el.closest('b') !== null),
    );
    expect(revenueFigure).toBeDefined();
    const bits = within(revenueFigure as HTMLElement);
    expect(bits.getByText('USD thousands')).toBeInTheDocument();
    expect(bits.getByRole('button', { name: 'Chart' })).toHaveAttribute('aria-pressed', 'true');
    expect(bits.getByRole('button', { name: 'Table' })).toHaveAttribute('aria-pressed', 'false');
    // The value paints in the table fallback, as a hover tooltip, and as the on-hover label.
    expect(bits.getAllByText('4,820.5').length).toBe(3);
    expect(
      bits.getByText('Source: Q3 Management Report, page 12, table 4.'),
    ).toBeInTheDocument();
    expect(bits.getByRole('img')).toHaveAttribute(
      'aria-label',
      'Line chart of revenue, USD thousands: Q4 2025 4,310.7, Q1 2026 4,402.3, Q2 2026 4,608.0, Q3 2026 4,820.5.',
    );
  });

  it('renders the Budget vs actual section: tiles, variance chart and detail table', async () => {
    render(<DashboardScreen user={USER} permissions={PERMISSIONS} />);

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Budget vs actual' }),
    ).toBeInTheDocument();

    // Summary tiles
    expect(screen.getByText('Revenue vs budget')).toBeInTheDocument();
    expect(screen.getAllByText('−3.1%').length).toBeGreaterThan(0);
    expect(screen.getByText('4,820.5 vs 4,975.0')).toBeInTheDocument();
    expect(screen.getByText('Largest overrun')).toBeInTheDocument();
    expect(screen.getAllByText('+25.9%').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Freight and logistics').length).toBeGreaterThan(0);

    // Variance figure
    expect(screen.getByText(messages.dashboard.varianceToBudget)).toBeInTheDocument();
    expect(screen.getByText(messages.dashboard.varianceSub)).toBeInTheDocument();
    expect(screen.getByText('Below budget')).toBeInTheDocument();
    expect(screen.getByText('Above budget')).toBeInTheDocument();
    const variance = screen.getByText('Actual 806.0 vs budget 640.0').closest('li');
    expect(variance).not.toBeNull();
    expect(within(variance as HTMLElement).getByText('+25.9%')).toBeInTheDocument();
    expect(within(variance as HTMLElement).getByText('Unfavorable')).toBeInTheDocument();
    const directLabour = screen.getByText('Actual 680.3 vs budget 700.0').closest('li');
    expect(within(directLabour as HTMLElement).getByText('Favorable')).toBeInTheDocument();
    // Largest variance first, smallest last
    const varianceRows = [
      ...new Set(
        screen.getAllByText(/vs budget/).map((node) => node.closest('li')),
      ),
    ].filter((node): node is HTMLLIElement => node !== null);
    expect(within(varianceRows[0]!).getByText('Freight and logistics')).toBeInTheDocument();
    expect(
      within(varianceRows[varianceRows.length - 1]!).getByText(
        'Operating expenses',
      ),
    ).toBeInTheDocument();

    // Detail table
    expect(screen.getByText('Detail')).toBeInTheDocument();
    expect(screen.getByText(messages.dashboard.detailSub)).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Line item' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Variance %' })).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader', { name: 'Result' })).toHaveLength(2);
    const cogsRow = screen.getByText('Cost of goods sold').closest('tr');
    expect(cogsRow).not.toBeNull();
    const cogsBits = within(cogsRow as HTMLElement);
    expect(cogsBits.getByText('2,998.2')).toBeInTheDocument();
    expect(cogsBits.getByText('2,845.0')).toBeInTheDocument();
    expect(cogsBits.getByText('+153.2')).toBeInTheDocument();
    expect(cogsBits.getByText('+5.4%')).toBeInTheDocument();
    expect(cogsBits.getByText('Unfavorable')).toBeInTheDocument();
    expect(
      screen.getAllByText('Source: Q3 Management Report, page 14, table 6.').length,
    ).toBeGreaterThan(0);
  });

  it('opens the 480px metric drawer from a KPI card', async () => {
    render(<DashboardScreen user={USER} permissions={PERMISSIONS} />);

    const cards = await screen.findAllByRole('button');
    const kpiCards = cards.filter((b) => /Gross margin/.test(b.textContent ?? ''));
    fireEvent.click(kpiCards[0] as HTMLElement);

    const drawer = screen.getByRole('complementary', { name: 'Metric details' });
    expect(drawer).toHaveClass('open');
    const bits = within(drawer);
    expect(bits.getByRole('heading', { name: 'Gross margin' })).toBeInTheDocument();
    expect(bits.getByText('% of revenue, Q3 2026')).toBeInTheDocument();
    expect(bits.getAllByText('37.8%').length).toBeGreaterThan(0);
    expect(bits.getByText('−3.4 pts')).toBeInTheDocument();
    expect(bits.getByText('vs Q2 2026')).toBeInTheDocument();
    expect(bits.getByText('Updating, figures may change.')).toBeInTheDocument();
    expect(bits.getByText('Calculated from revenue and cost of goods sold.')).toBeInTheDocument();
    expect(bits.getByText('Q3 Management Report')).toBeInTheDocument();
    expect(bits.getByText('page 12, table 4')).toBeInTheDocument();
    expect(bits.getByText('Q3 Cost Breakdown')).toBeInTheDocument();
    expect(bits.getByText('page 3, table 1')).toBeInTheDocument();
    expect(bits.getByRole('link', { name: 'Ask about this metric' })).toHaveAttribute(
      'href',
      '/ask',
    );
    expect(bits.getByRole('button', { name: messages.dashboard.closeDetails })).toBeInTheDocument();
  });

  it('shows the §3.5.6 empty state when a live backend reports no figures', async () => {
    stubFetchWithEmptyBackend();
    render(<DashboardScreen user={USER} permissions={PERMISSIONS} />);

    expect(await screen.findByText(messages.dashboard.noFigures)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Upload a document' })).toHaveAttribute(
      'href',
      '/upload',
    );
    expect(screen.queryAllByRole('button', { name: /Open details\.$/ })).toHaveLength(0);
  });
});
