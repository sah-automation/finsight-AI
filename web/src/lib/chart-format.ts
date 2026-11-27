/**
 * The prototype's number formatting (`prototype/charts.js` → `FC`).
 *
 * Every figure the dashboard paints is formatted here exactly the way the
 * approved prototype formats it: `en-US` grouping, one fraction by default and
 * a real minus sign (U+2212) instead of a hyphen.
 */

import type { SampleMetricType } from '@/lib/dashboard-sample';

export interface Delta {
  /** `+4.6%`, `−3.4 pts` … */
  text: string;
  /** Whether the movement counts as good for this metric. */
  good: boolean;
  /** Whether the value fell (drives the arrow direction). */
  down: boolean;
}

/** Prototype `FC.num`. */
export function num(value: number, digits = 1): string {
  return new Intl.NumberFormat('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
    .format(value)
    .replace('-', '−');
}

/** Prototype `fmtv` — the value as the card and drawer paint it. */
export function fmtValue(type: SampleMetricType, value: number): string {
  if (type === 'pct') return `${num(value, 1)}%`;
  if (type === 'days') return num(value, 0);
  return num(value, 1);
}

/** Prototype `FC.fmt` — the value with its unit, for tables and aria labels. */
export function fmtWithUnit(type: SampleMetricType, value: number): string {
  if (type === 'pct') return `${num(value, 1)}%`;
  if (type === 'days') return `${num(value, 0)} days`;
  if (type === 'months') return `${num(value, 1)} months`;
  return num(value, 1);
}

/** Prototype `tick` — the y-axis tick label. */
export function fmtTick(type: SampleMetricType, value: number): string {
  if (type === 'pct') return `${num(value, 0)}%`;
  if (type === 'days' || type === 'months') return num(value, 0);
  return num(value, 0);
}

/** Prototype `delta` — the change badge between two periods. */
export function deltaFor(
  values: readonly number[],
  index: number,
  type: SampleMetricType,
  up: boolean,
): Delta | undefined {
  if (index < 1) return undefined;
  const current = values[index];
  const previous = values[index - 1];
  if (current === undefined || previous === undefined) return undefined;
  const change = current - previous;
  const sign = change < 0 ? '−' : '+';
  const text =
    type === 'pct'
      ? `${sign}${num(Math.abs(change), 1)} pts`
      : `${sign}${num((Math.abs(change) / previous) * 100, 1)}%`;
  return { text, good: change >= 0 === up, down: change < 0 };
}

/** Prototype `sum` — the sentence a chart's `aria-label` speaks. */
export function ariaSum(
  prefix: string,
  labels: readonly string[],
  values: readonly number[],
  type: SampleMetricType,
): string {
  return `${prefix}: ${labels
    .map((label, i) => `${label} ${fmtWithUnit(type, values[i] ?? 0)}`)
    .join(', ')}.`;
}

/** Prototype `ql` — phones drop the century from quarter labels. */
export function shortQuarter(label: string, narrow: boolean): string {
  return narrow ? label.replace(/Q(\d) 20(\d\d)/, 'Q$1 $2') : label;
}
