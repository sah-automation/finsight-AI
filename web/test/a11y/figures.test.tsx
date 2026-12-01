import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import {
  FigureCard,
  FigTable,
  HBarsChart,
  LineChart,
  BarsChart,
  Spark,
} from '@/components/chart-figures';
import { ChartOutput } from '@/app/(app)/charts/chart-output';
import { MetricDrawer } from '@/app/(app)/dashboard/metric-drawer';
import { Badge } from '@/app/(app)/dashboard/kpi-badge';
import { KpiCard, type DashboardCard } from '@/app/(app)/dashboard/kpi-card';
import { TrendsSection } from '@/app/(app)/dashboard/trend-card';
import {
  SAMPLE_BUDGET_ITEMS,
  SAMPLE_BUDGET_SOURCE,
  SAMPLE_BUDGET_TILES,
  SAMPLE_DETAIL_ROWS,
  SAMPLE_VARIANCE_SCALE,
} from '@/lib/dashboard-sample';
import { VarianceCard } from '@/app/(app)/dashboard/variance-card';

import { expectNoSeriousViolations } from './harness';

/**
 * `vitest-axe` over the figure components shared by the Dashboard and the
 * Charts screen: every chart, its table fallback and the KPI furniture must
 * produce zero serious/critical violations (spec §5.5).
 */

const CARD: DashboardCard = {
  key: 'revenue',
  label: 'Revenue',
  value: '4,820.5',
  units: 'USD thousands',
  period: 'Q3 2026',
  delta: { text: '+4.6%', good: true, down: false },
  stale: false,
  sources: [['Q3 Management Report', 'page 12, table 4']],
  series: {
    labels: ['Q4 2025', 'Q1 2026', 'Q2 2026', 'Q3 2026'],
    values: [3900.1, 4105.2, 4607.9, 4820.5],
    type: 'usdk',
  },
};

const TREND_LABELS = ['Q4 2025', 'Q1 2026', 'Q2 2026', 'Q3 2026'];
const TREND_VALUES = [3900.1, 4105.2, 4607.9, 4820.5];

const BREAKDOWN_ITEMS = [
  { label: 'Cost of goods', value: 2140.2, text: '2,140.2  (44%)' },
  { label: 'Payroll', value: 1480.6, text: '1,480.6  (31%)' },
  { label: 'Other', value: 1199.7, text: '1,199.7  (25%)' },
];

const EXPORT_META = {
  chartId: 'revenue_trend',
  companyName: 'Northwind Traders Ltd',
  companySlug: 'northwind0001',
  generatedAt: '2026-10-12T09:00:00.000Z',
  periodRange: 'Q4 2025 – Q3 2026',
  currency: 'USD',
  units: 'USD thousands',
  sources: [{ title: 'Q3 Management Report', version: 'page 12, table 4' }],
};

describe('chart figures accessibility (vitest-axe)', () => {
  it('LineChart exposes a spoken label and a focusable figure', async () => {
    const { container } = render(
      <LineChart
        labels={TREND_LABELS}
        values={TREND_VALUES}
        type="usdk"
        ariaLabel="Line chart of revenue, USD thousands. 3,900.1 at Q4 2025 to 4,820.5 at Q3 2026."
      />,
    );
    await expectNoSeriousViolations(container);

    const figure = screen.getByRole('img');
    expect(figure).toHaveAttribute('tabindex', '0');
    expect(figure.getAttribute('aria-label')).toContain('4,820.5');
  });

  it('BarsChart exposes a spoken label', async () => {
    const { container } = render(
      <BarsChart
        labels={['Q2 2026', 'Q3 2026']}
        values={[4607.9, 4820.5]}
        type="usdk"
        ariaLabel="Bar chart. 4,607.9 at Q2 2026 to 4,820.5 at Q3 2026."
        highlightIndex={1}
      />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('img')).toHaveAttribute('tabindex', '0');
  });

  it('HBarsChart exposes a spoken label', async () => {
    const { container } = render(
      <HBarsChart
        items={BREAKDOWN_ITEMS}
        ariaLabel="Bar chart. Cost of goods 2,140.2 (44%), Payroll 1,480.6 (31%), Other 1,199.7 (25%)."
      />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('img')).toHaveAttribute('tabindex', '0');
  });

  it('the decorative sparkline stays hidden from assistive tech', async () => {
    const { container } = render(<Spark values={TREND_VALUES} />);
    await expectNoSeriousViolations(container);
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });

  it('FigTable is a real table with scoped header cells', async () => {
    const { container } = render(
      <FigTable
        head={['Quarter', 'Revenue']}
        rows={TREND_LABELS.map((label, i) => [label, `${TREND_VALUES[i]}`])}
        right={[1]}
      />,
    );
    await expectNoSeriousViolations(container);

    const headers = screen.getAllByRole('columnheader');
    expect(headers).toHaveLength(2);
    for (const header of headers) expect(header).toHaveAttribute('scope', 'col');
    expect(screen.getAllByRole('row')).toHaveLength(TREND_LABELS.length + 1);
  });

  it('FigureCard toggles chart and table with aria-pressed', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <FigureCard
        title="Revenue"
        sub="USD thousands"
        chart={<LineChart labels={TREND_LABELS} values={TREND_VALUES} type="usdk" ariaLabel="Line chart of revenue." />}
        table={<FigTable head={['Quarter', 'Revenue']} rows={[]} right={[1]} />}
        caption="Source: Q3 Management Report, page 12, table 4."
      />,
    );
    await expectNoSeriousViolations(container);

    const group = screen.getByRole('group', { name: 'Chart or table' });
    const chartButton = within(group).getByRole('button', { name: 'Chart' });
    const tableButton = within(group).getByRole('button', { name: 'Table' });
    expect(chartButton).toHaveAttribute('aria-pressed', 'true');
    expect(tableButton).toHaveAttribute('aria-pressed', 'false');

    await user.click(tableButton);
    expect(tableButton).toHaveAttribute('aria-pressed', 'true');
    expect(chartButton).toHaveAttribute('aria-pressed', 'false');
    await expectNoSeriousViolations(container);
  });

  it('ChartOutput renders the figure card, summary and export controls', async () => {
    const { container } = render(
      <ChartOutput
        title="Revenue trend"
        sub="USD thousands"
        caption="Source: Q3 Management Report, page 12, table 4."
        summary="Revenue rose from 3,900.1 in Q4 2025 to 4,820.5 in Q3 2026."
        labels={TREND_LABELS}
        values={TREND_VALUES}
        formatType="usdk"
        seriesType="trend_line"
        tableHead={['Quarter', 'Revenue']}
        tableRows={TREND_LABELS.map((label, i) => [label, `${TREND_VALUES[i]}`])}
        canExport
        exportMeta={EXPORT_META}
      />,
    );
    await expectNoSeriousViolations(container);

    expect(screen.getByText('Revenue trend')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Image' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'PDF' })).toBeInTheDocument();
    expect(
      screen.getByText('Revenue rose from 3,900.1 in Q4 2025 to 4,820.5 in Q3 2026.'),
    ).toBeInTheDocument();
  });

  it('ChartOutput guard state (fewer than two periods) stays accessible', async () => {
    const { container } = render(
      <ChartOutput
        title="Cash flow comparison"
        sub="USD thousands"
        caption=""
        summary=""
        labels={[]}
        values={[]}
        formatType="usdk"
        seriesType="comparison_bar"
        tableHead={['Period', 'Cash flow']}
        tableRows={[]}
        canExport={false}
        exportMeta={EXPORT_META}
        guard={{
          reason: 'Choose at least 2 periods.',
          hint: 'Use the list of periods to choose 2 to 4 periods.',
        }}
      />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByText('Choose at least 2 periods.')).toBeInTheDocument();
  });
});

describe('dashboard figure furniture accessibility (vitest-axe)', () => {
  it('KPI card opens the drawer from a labelled button', async () => {
    const onOpen = vi.fn();
    const { container } = render(<KpiCard card={CARD} onOpen={onOpen} />);
    await expectNoSeriousViolations(container);

    const card = screen.getByRole('button', {
      name: 'Revenue, 4,820.5, USD thousands, Q3 2026. Open details.',
    });
    expect(card).toBeInTheDocument();
    expect(within(card).getByText('+4.6%')).toBeInTheDocument();
  });

  it('KPI badge tones always print their text', async () => {
    const { container } = render(
      <div>
        <Badge tone="ok" direction="up">
          +4.6%
        </Badge>
        <Badge tone="bad" direction="down">
          −3.4 pts
        </Badge>
        <Badge tone="warn">Updating, figures may change</Badge>
        <Badge tone="info">Estimated</Badge>
      </div>,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByText('+4.6%')).toBeInTheDocument();
    expect(screen.getByText('−3.4 pts')).toBeInTheDocument();
  });

  it('metric drawer is a labelled complementary region with a close control', async () => {
    const { container } = render(<MetricDrawer open card={CARD} onClose={() => {}} />);
    await expectNoSeriousViolations(container);

    expect(screen.getByRole('complementary', { name: 'Metric details' })).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Close details' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Revenue' })).toBeInTheDocument();
  });

  it('Trends section (both figures with table fallbacks)', async () => {
    const { container } = render(<TrendsSection periodIndex={7} range={4} />);
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('heading', { level: 2, name: 'Trends' })).toBeInTheDocument();
    // Two figures, each with its own Chart/Table toggle.
    expect(screen.getAllByRole('group', { name: 'Chart or table' })).toHaveLength(2);
  });

  it('Budget vs actual summary, variance figure and detail table', async () => {
    const { container } = render(
      <VarianceCard
        tiles={SAMPLE_BUDGET_TILES}
        items={SAMPLE_BUDGET_ITEMS}
        detailRows={SAMPLE_DETAIL_ROWS}
        mx={SAMPLE_VARIANCE_SCALE}
        source={SAMPLE_BUDGET_SOURCE}
      />,
    );
    await expectNoSeriousViolations(container);

    expect(screen.getByRole('group', { name: 'Chart or table' })).toBeInTheDocument();
    expect(screen.getAllByRole('table').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Unfavorable').length).toBeGreaterThanOrEqual(1);
  });
});
