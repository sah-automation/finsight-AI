import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { BarsChart, HBarsChart, LineChart, FigureCard, FigTable } from '@/components/chart-figures';
import { Badge } from '@/app/(app)/dashboard/kpi-badge';
import { KpiCard, type DashboardCard } from '@/app/(app)/dashboard/kpi-card';
import { VarianceCard } from '@/app/(app)/dashboard/variance-card';
import { fmtWithUnit } from '@/lib/chart-format';
import { messages } from '@/lib/messages';
import {
  SAMPLE_BUDGET_ITEMS,
  SAMPLE_BUDGET_SOURCE,
  SAMPLE_BUDGET_TILES,
  SAMPLE_DETAIL_ROWS,
  SAMPLE_VARIANCE_SCALE,
} from '@/lib/dashboard-sample';

/**
 * "Series never distinguished by colour alone" (phase2_spec §5.5): every mark
 * a chart colours must also carry a printed value or label, so a reader who
 * cannot distinguish the colours (or the opacity step) still gets every
 * number, and the badges/notices repeat their tone in words.
 */

const LABELS = ['Q4 2025', 'Q1 2026', 'Q2 2026', 'Q3 2026'];
const VALUES = [4310.7, 4402.3, 4608.0, 4820.5];

const CARD: DashboardCard = {
  key: 'revenue',
  label: 'Revenue',
  value: '4,820.5',
  units: 'USD thousands',
  period: 'Q3 2026',
  delta: { text: '+4.6%', good: true, down: false },
  stale: false,
  sources: [['Q3 Management Report', 'page 12, table 4']],
  series: { labels: LABELS, values: VALUES, type: 'usdk' },
};

describe('chart series are never distinguished by colour alone', () => {
  it('LineChart prints the value at every point and speaks it in the label', () => {
    const ariaLabel = `Line chart of revenue, USD thousands: ${LABELS.map(
      (label, i) => `${label} ${fmtWithUnit('usdk', VALUES[i] ?? 0)}`,
    ).join(', ')}.`;
    const { container } = render(
      <LineChart labels={LABELS} values={VALUES} type="usdk" ariaLabel={ariaLabel} />,
    );

    const points = container.querySelectorAll('g.chart-point');
    expect(points).toHaveLength(VALUES.length);
    points.forEach((point, index) => {
      const printed = [...point.querySelectorAll('text')].map((node) => node.textContent);
      const expected = fmtWithUnit('usdk', VALUES[index] ?? 0);
      // The coloured dot is never the only carrier of the figure.
      expect(printed, `point ${index} prints its value`).toContain(expected);
      expect(point.querySelector('title')?.textContent).toBe(expected);
    });

    // …and the whole series is spoken without seeing the line at all.
    VALUES.forEach((value) => {
      expect(ariaLabel).toContain(fmtWithUnit('usdk', value));
    });
    LABELS.forEach((label) => expect(ariaLabel).toContain(label));
  });

  it('BarsChart prints every bar value regardless of its opacity step', () => {
    const { container } = render(
      <BarsChart
        labels={LABELS}
        values={VALUES}
        type="usdk"
        ariaLabel="Bar chart."
        highlightIndex={VALUES.length - 1}
      />,
    );

    const bars = [...container.querySelectorAll('rect')];
    expect(bars).toHaveLength(VALUES.length);
    // The highlight is an opacity step (1 vs 0.35) — colour intensity alone
    // must never be the signal, so each bar also prints its figure.
    const printed = [...container.querySelectorAll('text')].map((node) => node.textContent);
    VALUES.forEach((value) => {
      expect(printed).toContain(fmtWithUnit('usdk', value));
    });
    LABELS.forEach((label) => expect(printed).toContain(label));
  });

  it('HBarsChart prints the label and figure beside every bar', () => {
    const items = [
      { label: 'Cost of goods', value: 2140.2, text: '2,140.2  (44%)' },
      { label: 'Payroll', value: 1480.6, text: '1,480.6  (31%)' },
      { label: 'Other', value: 1199.7, text: '1,199.7  (25%)' },
    ];
    const { container } = render(
      <HBarsChart items={items} ariaLabel="Bar chart." />,
    );

    const groups = [...container.querySelectorAll('svg > g')];
    expect(groups).toHaveLength(items.length);
    groups.forEach((group, index) => {
      const item = items[index];
      expect(item).toBeDefined();
      const text = group.textContent ?? '';
      // Row label, printed figure and share: nothing needs the bar's colour.
      expect(text).toContain(item?.label);
      expect(text).toContain(item?.text);
    });
  });

  it('variance bars repeat their tone in words, not just red/green', () => {
    const { container } = render(
      <VarianceCard
        tiles={SAMPLE_BUDGET_TILES}
        items={SAMPLE_BUDGET_ITEMS}
        detailRows={SAMPLE_DETAIL_ROWS}
        mx={SAMPLE_VARIANCE_SCALE}
        source={SAMPLE_BUDGET_SOURCE}
      />,
    );

    const rows = [...container.querySelectorAll('li.vr')];
    expect(rows.length).toBeGreaterThan(0);
    for (const row of rows) {
      // The coloured bar element …
      expect(row.querySelector('.vb')).not.toBeNull();
      // … always sits beside the printed variance, the worded result badge
      // and the screen-reader sentence that spells the pair out.
      expect(row.querySelector('.vv')?.textContent ?? '').toMatch(/^[+−]/);
      expect(
        within(row as HTMLElement).getByText(/Favorable|Unfavourable|Unfavorable/),
      ).toBeInTheDocument();
      expect(row.querySelector('.sr')?.textContent ?? '').toContain('versus budget');
    }
  });

  it('KPI change badges print their figure and use a shape, not a colour', () => {
    const onOpen = vi.fn();
    render(<KpiCard card={CARD} onOpen={onOpen} />);

    const card = screen.getByRole('button');
    const badge = within(card as HTMLElement).getByText('+4.6%');
    expect(badge).toBeInTheDocument();
    // The arrow is an aria-hidden shape; the number carries the meaning.
    expect(badge.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    expect(badge.textContent).toContain('+4.6%');
  });

  it('every badge tone carries readable text', () => {
    const tones = [
      { tone: 'ok' as const, text: 'Favorable' },
      { tone: 'bad' as const, text: 'Unfavorable' },
      { tone: 'warn' as const, text: messages.dashboard.stale },
      { tone: 'info' as const, text: 'Estimated' },
    ];
    const { container } = render(
      <div>
        {tones.map(({ tone, text }) => (
          <Badge key={tone} tone={tone}>
            {text}
          </Badge>
        ))}
      </div>,
    );

    for (const { text } of tones) {
      const badge = screen.getByText(text);
      expect(badge.textContent?.trim()).toBe(text);
    }
    expect(container.querySelectorAll('.badge')).toHaveLength(tones.length);
  });

  it('the figure card keeps the same data reachable as a table', async () => {
    const { container } = render(
      <FigureCard
        title="Revenue"
        sub="USD thousands"
        chart={
          <LineChart
            labels={LABELS}
            values={VALUES}
            type="usdk"
            ariaLabel="Line chart of revenue, USD thousands."
          />
        }
        table={
          <FigTable
            head={['Quarter', 'Revenue']}
            rows={LABELS.map((label, i) => [label, fmtWithUnit('usdk', VALUES[i] ?? 0)])}
            right={[1]}
          />
        }
      />,
    );

    // The table toggle is part of the figure, so no figure is chart-only.
    const group = screen.getByRole('group', { name: messages.charts.chartOrTable });
    expect(within(group).getByRole('button', { name: messages.charts.table })).toHaveAttribute(
      'aria-pressed',
      'false',
    );

    const rows = [...container.querySelectorAll('tbody tr')];
    expect(rows).toHaveLength(VALUES.length);
    VALUES.forEach((value) => {
      expect(container.textContent).toContain(fmtWithUnit('usdk', value));
    });
  });
});
