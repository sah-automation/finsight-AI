'use client';

import { FigTable, FigureCard } from '@/components/chart-figures';
import type { SampleBudgetItem } from '@/lib/dashboard-sample';
import { num } from '@/lib/chart-format';
import { messages } from '@/lib/messages';

import { Badge } from './kpi-badge';

/**
 * A bar centered at 50% whose width encodes `|variance| / mx` — mirrors the
 * prototype's hand-drawn variance rows (`prototype/dashboard.html` lines
 * 116-118), not a recharts bar chart.
 */
interface VarianceBarProps {
  label: string;
  actual: string;
  budget: string;
  variance: number;
  text: string;
  unfavourable: boolean;
  mx: number;
  narrow: boolean;
}

/** Mobile/desktop width the prototype uses: narrow?32:40 percent of scale. */
const BAR_SCALE = (narrow: boolean) => (narrow ? 32 : 40);

function VarianceBar({
  label,
  actual,
  budget,
  variance,
  text,
  unfavourable,
  mx,
  narrow,
}: VarianceBarProps) {
  const width = ((Math.abs(variance) / mx) * BAR_SCALE(narrow)).toFixed(1);
  const negative = variance < 0;
  const color = unfavourable ? 'var(--negative)' : 'var(--positive)';
  return (
    <li className="vr">
      <div className="vl">
        <b>{label}</b>
        <span>Actual {actual} vs budget {budget}</span>
      </div>
      <div className="vt" aria-hidden="true">
        <i
          className="vb"
          style={{
            [negative ? 'right' : 'left']: '50%',
            width: `${width}%`,
            background: color,
          }}
        />
        <b
          className="vv num"
          style={{
            [negative ? 'right' : 'left']: `calc(50% + ${width}% + 8px)`,
          }}
        >
          {text}
        </b>
      </div>
      <Badge tone={unfavourable ? 'bad' : 'ok'}>
        {unfavourable ? messages.dashboard.unfavorable : messages.dashboard.favorable}
      </Badge>
      <span className="sr">
        {messages.dashboard.versusBudget(text, unfavourable ? messages.dashboard.unfavorable : messages.dashboard.favorable)}
      </span>
    </li>
  );
}

interface VarianceChartProps {
  items: SampleBudgetItem[];
  mx: number;
  narrow: boolean;
}

export function VarianceChart({ items, mx, narrow }: VarianceChartProps) {
  return (
    <>
      <div className="vax" aria-hidden="true">
        <span></span>
        <span className="vax2">
          <em>{messages.dashboard.belowBudget}</em>
          <em>{messages.dashboard.aboveBudget}</em>
        </span>
        <span></span>
      </div>
      <ul className="vlist">
        {items.map((item) => {
          const sign = item.variance < 0 ? '−' : '+';
          const text = `${sign}${num(Math.abs(item.variance), 1)}%`;
          return (
            <VarianceBar
              key={item.label}
              label={item.label}
              actual={item.actual}
              budget={item.budget}
              variance={item.variance}
              text={text}
              unfavourable={item.unfavourable}
              mx={mx}
              narrow={narrow}
            />
          );
        })}
      </ul>
    </>
  );
}

export interface VarianceCardProps {
  tiles: { label: string; value: string; note: string }[];
  items: SampleBudgetItem[];
  detailRows: {
    label: string;
    actual: string;
    budget: string;
    variance: string;
    variancePct: string;
    unfavourable: boolean;
  }[];
  mx: number;
  source: { document: string; detail: string };
}

/**
 * The prototype's Budget vs actual section: summary tiles, variance figure
 * (chart/table toggle) and detail figure table (`prototype/dashboard.html`
 * lines 113-123).
 */
export function VarianceCard({
  tiles,
  items,
  detailRows,
  mx,
  source,
}: VarianceCardProps) {
  const narrow = typeof window !== 'undefined' && window.innerWidth <= 640;

  const varianceHead = [
    messages.dashboard.columns.item,
    messages.dashboard.columns.actual,
    messages.dashboard.columns.budget,
    messages.dashboard.columns.variance,
    messages.dashboard.columns.result,
  ];
  const varianceRows = items.map((item) => [
    item.label,
    item.actual,
    item.budget,
    `${item.variance < 0 ? '−' : '+'}${num(Math.abs(item.variance), 1)}`,
    <Badge
      key="result"
      tone={item.unfavourable ? 'bad' : 'ok'}
    >
      {item.unfavourable
        ? messages.dashboard.unfavorable
        : messages.dashboard.favorable}
    </Badge>,
  ]);

  const detailHead = [
    messages.dashboard.columns.lineItem,
    messages.dashboard.columns.actual,
    messages.dashboard.columns.budget,
    messages.dashboard.columns.variance,
    messages.dashboard.columns.variancePct,
    messages.dashboard.columns.result,
  ];
  const detailRowsCells = detailRows.map((row) => [
    row.label,
    row.actual,
    row.budget,
    row.variance,
    row.variancePct,
    <Badge
      key="result"
      tone={row.unfavourable ? 'bad' : 'ok'}
    >
      {row.unfavourable
        ? messages.dashboard.unfavorable
        : messages.dashboard.favorable}
    </Badge>,
  ]);

  return (
    <>
      {/* Summary tiles */}
      <div className="bts">
        {tiles.map((tile) => (
          <div className="bt" key={tile.label}>
            <div className="kl">{tile.label}</div>
            <div className="bv num">{tile.value}</div>
            <div className="kd">
              <Badge tone="bad">{messages.dashboard.unfavorable}</Badge>
              {tile.note}
            </div>
          </div>
        ))}
      </div>

      {/* Variance figure — Chart / Table toggle */}
      <FigureCard
        title={messages.dashboard.varianceToBudget}
        sub={messages.dashboard.varianceSub}
        chart={
          <VarianceChart items={items} mx={mx} narrow={narrow} />
        }
        table={
          <FigTable
            head={varianceHead}
            rows={varianceRows}
            right={[1, 2, 3]}
          />
        }
        caption={`Source: ${source.document}, ${source.detail}.`}
      />

      {/* Detail figure table */}
      <figure className="fcard">
        <div className="fh">
          <div>
            <b>{messages.dashboard.detail}</b>
            <span>{messages.dashboard.detailSub}</span>
          </div>
        </div>
        <div className="cv">
          <FigTable head={detailHead} rows={detailRowsCells} right={[1, 2, 3, 4]} />
        </div>
        <figcaption>{`Source: ${source.document}, ${source.detail}.`}</figcaption>
      </figure>
    </>
  );
}
