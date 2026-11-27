'use client';

import {
  SAMPLE_KPIS,
  SAMPLE_QUARTERS,
  sampleCaption,
  type SampleMetric,
} from '@/lib/dashboard-sample';
import { FigureCard, FigTable, LineChart } from '@/components/chart-figures';
import { ariaSum, fmtWithUnit } from '@/lib/chart-format';
import { messages } from '@/lib/messages';

/**
 * The prototype's Trends section: two line charts over the selected window
 * (`prototype/dashboard.html` → `draw()`), each with a table fallback.
 *
 * TODO(remove): renders the sample dataset only; delete with
 * `dashboard-sample.ts` once the API serves chart series.
 */
export interface TrendsSectionProps {
  periodIndex: number;
  range: number;
}

interface TrendFigure {
  metric: SampleMetric;
  sub: string;
  /** The prototype names Revenue's axis but not Gross margin's. */
  withUnits: boolean;
}

export function TrendsSection({ periodIndex, range }: TrendsSectionProps) {
  const start = Math.max(0, periodIndex - range + 1);
  const labels = SAMPLE_QUARTERS.slice(start, periodIndex + 1);

  const revenue = SAMPLE_KPIS.find((metric) => metric.id === 'rev');
  const grossMargin = SAMPLE_KPIS.find((metric) => metric.id === 'gm');
  if (!revenue || !grossMargin) return null;

  const figures: TrendFigure[] = [
    { metric: revenue, sub: 'USD thousands', withUnits: true },
    { metric: grossMargin, sub: 'Percent of revenue', withUnits: false },
  ];

  return (
    <>
      <h2 className="sec">{messages.dashboard.trends}</h2>
      <div className="grid2">
        {figures.map(({ metric, sub, withUnits }) => {
          const values = metric.values.slice(start, periodIndex + 1);
          const source = metric.sources[0];
          const prefix = withUnits
            ? `Line chart of ${metric.label.toLowerCase()}, ${metric.units}`
            : `Line chart of ${metric.label.toLowerCase()}`;
          return (
            <FigureCard
              key={metric.id}
              title={metric.label}
              sub={sub}
              chart={
                <LineChart
                  labels={labels}
                  values={values}
                  type={metric.type}
                  ariaLabel={ariaSum(prefix, labels, values, metric.type)}
                />
              }
              table={
                <FigTable
                  head={['Quarter', metric.label]}
                  rows={labels.map((label, i) => [
                    label,
                    fmtWithUnit(metric.type, values[i] ?? 0),
                  ])}
                  right={[1]}
                />
              }
              caption={source ? sampleCaption(source) : undefined}
            />
          );
        })}
      </div>
    </>
  );
}
