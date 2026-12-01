'use client';

import { useSyncExternalStore, useState, type ReactNode } from 'react';

import { messages } from '@/lib/messages';

import { fmtTick, fmtWithUnit, shortQuarter } from '@/lib/chart-format';

/**
 * The prototype's SVG chart helpers (`prototype/charts.js` → `FC`), ported to
 * React once and shared by the Dashboard and the Charts screen so the two
 * screens cannot drift apart. The charts are drawn from the API's figures —
 * this module only shapes them, it never computes a value the server did not
 * send (ADR-0010).
 *
 * Replacing this with Recharts (ADR-0010's research recommendation) is a swap
 * inside this one module: the screen props are a payload — labels, values,
 * format type, aria label — not a renderer.
 */

/** Prototype `narrow()`: phones draw at the real width so type stays 11–12px. */
function subscribe(onChange: () => void): () => void {
  window.addEventListener('resize', onChange);
  return () => window.removeEventListener('resize', onChange);
}

function useChartWidth(): { width: number; narrow: boolean } {
  const innerWidth = useSyncExternalStore(
    subscribe,
    () => window.innerWidth,
    () => null,
  );
  const narrow = innerWidth !== null && innerWidth <= 640;
  return { width: innerWidth ?? 1280, narrow };
}

const CHART_HEIGHT = 220;
const CHART_TOP = 28;
const CHART_BOTTOM = 32;

interface LineChartProps {
  labels: readonly string[];
  values: readonly number[];
  type: Parameters<typeof fmtTick>[0];
  ariaLabel: string;
}

/** Prototype `FC.line`. */
export function LineChart({ labels, values, type, ariaLabel }: LineChartProps) {
  const { width, narrow } = useChartWidth();
  const w = narrow ? Math.max(280, Math.min(560, width - 72)) : 640;
  const left = narrow ? 40 : 52;
  const right = narrow ? 16 : 24;

  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const padding = (hi - lo) * 0.25 || 1;
  const y0 = lo - padding;
  const y1 = hi + padding;
  const x = (i: number): number =>
    left + (i * (w - left - right)) / Math.max(values.length - 1, 1);
  const y = (value: number): number =>
    CHART_TOP + ((y1 - value) * (CHART_HEIGHT - CHART_TOP - CHART_BOTTOM)) / (y1 - y0);

  const points = values.map((value, i) => `${x(i)},${y(value)}`).join(' ');

  return (
    <svg
      viewBox={`0 0 ${w} ${CHART_HEIGHT}`}
      width={w}
      height={CHART_HEIGHT}
      role="img"
      aria-label={ariaLabel}
      /* Keyboard users reach the figure itself; the table fallback carries the
         exact figures for anyone who cannot read the drawn marks. */
      tabIndex={0}
      style={{ width: '100%', height: 'auto' }}
    >
      <ChartGrid lo={y0} hi={y1} y={y} type={type} left={left} right={right} width={w} />
      <polyline
        points={points}
        fill="none"
        stroke="var(--accent)"
        strokeWidth={2}
      />
      {values.map((value, i) => {
        const last = i === values.length - 1;
        return (
          <g key={i} className="chart-point">
            <circle
              cx={x(i)}
              cy={y(value)}
              r={last ? 5 : 3.5}
              fill={last ? 'var(--accent)' : 'var(--bg-surface)'}
              stroke="var(--accent)"
              strokeWidth={2}
            >
              <title>{fmtWithUnit(type, value)}</title>
            </circle>
            <text
              className="chart-point-value"
              x={x(i)}
              y={y(value) - 14}
              textAnchor="middle"
              fontSize={11}
              fontWeight={600}
              fill="var(--text-primary)"
            >
              {fmtWithUnit(type, value)}
            </text>
            <text
              x={x(i)}
              y={CHART_HEIGHT - 10}
              textAnchor="middle"
              fontSize={11}
              fill="var(--text-muted)"
            >
              {shortQuarter(labels[i] ?? '', narrow)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** Four horizontal gridlines with unit-formatted y ticks (prototype `grid`). */
function ChartGrid({
  lo,
  hi,
  y,
  type,
  left,
  right,
  width,
}: {
  lo: number;
  hi: number;
  y: (value: number) => number;
  type: Parameters<typeof fmtTick>[0];
  left: number;
  right: number;
  width: number;
}) {
  return (
    <>
      {[0, 1, 2, 3].map((i) => {
        const tick = lo + ((hi - lo) * i) / 3;
        return (
          <g key={i}>
            <line
              x1={left}
              x2={width - right}
              y1={y(tick)}
              y2={y(tick)}
              stroke="var(--border-subtle)"
            />
            <text
              x={left - 8}
              y={y(tick) + 4}
              textAnchor="end"
              fill="var(--text-muted)"
              fontSize={11}
            >
              {fmtTick(type, tick)}
            </text>
          </g>
        );
      })}
    </>
  );
}

interface BarsChartProps {
  labels: readonly string[];
  values: readonly number[];
  type: Parameters<typeof fmtTick>[0];
  ariaLabel: string;
  /** Prototype `hi`: the bar drawn at full opacity (defaults to the last). */
  highlightIndex?: number;
}

/** Prototype `FC.bars` — the vertical bars behind a period comparison. */
export function BarsChart({ labels, values, type, ariaLabel, highlightIndex }: BarsChartProps) {
  const { width, narrow } = useChartWidth();
  const w = narrow ? Math.max(280, Math.min(560, width - 72)) : 640;
  const left = narrow ? 40 : 52;
  const right = narrow ? 16 : 24;

  const n = values.length;
  const hi = Math.max(...values) * 1.15;
  const y = (value: number): number =>
    CHART_TOP + ((hi - value) * (CHART_HEIGHT - CHART_TOP - CHART_BOTTOM)) / hi;
  const barWidth = Math.min(64, ((w - left - right) / Math.max(n, 1)) * 0.55);
  const highlighted = highlightIndex ?? n - 1;

  return (
    <svg
      viewBox={`0 0 ${w} ${CHART_HEIGHT}`}
      width={w}
      height={CHART_HEIGHT}
      role="img"
      aria-label={ariaLabel}
      tabIndex={0}
      style={{ width: '100%', height: 'auto' }}
    >
      <ChartGrid lo={0} hi={hi} y={y} type={type} left={left} right={right} width={w} />
      {values.map((value, i) => {
        const cx = left + ((i + 0.5) * (w - left - right)) / Math.max(n, 1);
        const top = y(value);
        return (
          <g key={i}>
            <rect
              x={cx - barWidth / 2}
              y={top}
              width={barWidth}
              height={y(0) - top}
              rx={3}
              fill="var(--accent)"
              fillOpacity={highlighted === i ? 1 : 0.35}
            />
            <text
              x={cx}
              y={top - 8}
              textAnchor="middle"
              fontSize={12}
              fontWeight={600}
              fill="var(--text-primary)"
            >
              {fmtWithUnit(type, value)}
            </text>
            <text
              x={cx}
              y={CHART_HEIGHT - 10}
              textAnchor="middle"
              fontSize={11}
              fill="var(--text-muted)"
            >
              {shortQuarter(labels[i] ?? '', narrow)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export interface HBarItem {
  label: string;
  value: number;
  /** Printed beside the bar — the prototype's `value  (share%)` run-up text. */
  text: string;
  note?: string;
}

interface HBarsChartProps {
  items: readonly HBarItem[];
  ariaLabel: string;
}

/** Prototype `FC.hbars` — the horizontal bars behind a breakdown. */
export function HBarsChart({ items, ariaLabel }: HBarsChartProps) {
  const { width, narrow } = useChartWidth();
  const w = narrow ? Math.max(280, Math.min(560, width - 72)) : 640;

  const note = items.some((item) => item.note !== undefined);
  const rowHeight = narrow ? (note ? 62 : 46) : 40;
  const h = items.length * rowHeight + 16;
  const x0 = narrow ? 8 : 190;
  const x1 = narrow ? w - 108 : w - 110;
  const negative = items.some((item) => item.value < 0);
  const max = Math.max(...items.map((item) => Math.abs(item.value)), 1);
  const zero = negative ? (x0 + x1) / 2 : x0;
  const scale = (negative ? (x1 - x0) / 2 : x1 - x0) / max;

  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      width={w}
      height={h}
      role="img"
      aria-label={ariaLabel}
      tabIndex={0}
      style={{ width: '100%', height: 'auto' }}
    >
      {negative ? (
        <line
          x1={zero}
          x2={zero}
          y1={4}
          y2={h - 4}
          stroke="var(--border-strong)"
        />
      ) : null}
      {items.map((item, i) => {
        const top = 8 + i * rowHeight;
        const cy = narrow ? top + (note ? 44 : 30) : top + rowHeight / 2;
        const barLength = Math.abs(item.value) * scale;
        const x = item.value < 0 ? zero - barLength : zero;
        const textX = item.value < 0 ? x - 8 : x + barLength + 8;
        const labelFill = item.label;
        return (
          <g key={item.label}>
            {narrow ? (
              <>
                <text x={0} y={top + 14} fontSize={13} fill="var(--text-primary)">
                  {labelFill}
                </text>
                {item.note ? (
                  <text x={0} y={top + 29} fontSize={11} fill="var(--text-muted)">
                    {item.note}
                  </text>
                ) : null}
              </>
            ) : (
              <>
                <text
                  x={0}
                  y={cy - (item.note ? 2 : 4)}
                  fontSize={13}
                  fill="var(--text-primary)"
                >
                  {labelFill}
                </text>
                {item.note ? (
                  <text x={0} y={cy + 12} fontSize={11} fill="var(--text-muted)">
                    {item.note}
                  </text>
                ) : null}
              </>
            )}
            <rect
              x={x}
              y={cy - 9}
              width={Math.max(barLength, 2)}
              height={18}
              rx={3}
              fill="var(--accent)"
            />
            <text
              x={textX}
              y={cy + 4}
              textAnchor={item.value < 0 ? 'end' : 'start'}
              fontSize={12}
              fontWeight={600}
              fill="var(--text-primary)"
            >
              {item.text}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** Prototype `FC.spark` — the 96×28 sparkline on every KPI card. */
export function Spark({ values }: { values: readonly number[] }) {
  const w = 96;
  const h = 28;
  const lo = Math.min(...values);
  const range = Math.max(...values) - lo || 1;
  const step = Math.max(values.length - 1, 1);
  const points = values.map((value, i) => [
    2 + (i * (w - 4)) / step,
    h - 3 - ((value - lo) * (h - 6)) / range,
  ]);
  const last = points[points.length - 1];
  const lx = last?.[0] ?? w - 2;
  const ly = last?.[1] ?? h - 3;

  return (
    <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden="true">
      <polyline
        points={points.map(([px = 0, py = 0]) => `${px.toFixed(1)},${py.toFixed(1)}`).join(' ')}
        fill="none"
        stroke="var(--text-muted)"
        strokeWidth={1.5}
      />
      <circle cx={lx} cy={ly} r={2.5} fill="var(--accent)" />
    </svg>
  );
}

export interface FigTableProps {
  head: readonly string[];
  rows: readonly (readonly ReactNode[])[];
  /** Column indexes that align right. */
  right: readonly number[];
}

/** Prototype `FC.table` — the table fallback under every chart. */
export function FigTable({ head, rows, right }: FigTableProps) {
  return (
    <div className="fig" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {head.map((column, i) => (
              <th key={column} scope="col" className={right.includes(i) ? 'r' : undefined}>
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((cell, cellIndex) => (
                <td
                  key={cellIndex}
                  className={right.includes(cellIndex) ? 'r num' : undefined}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export interface FigureCardProps {
  title: string;
  sub: string;
  chart: ReactNode;
  table: ReactNode;
  caption?: string;
  /** Trailing controls in the card header — the prototype's Image/PDF export. */
  actions?: ReactNode;
}

/** Prototype `FC.card` — a figure with a Chart/Table toggle. */
export function FigureCard({ title, sub, chart, table, caption, actions }: FigureCardProps) {
  const [view, setView] = useState<'chart' | 'table'>('chart');

  return (
    <figure className="fcard">
      <div className="fh">
        <div>
          <b>{title}</b>
          <span>{sub}</span>
        </div>
        <div className="fa">
          <div className="seg2" role="group" aria-label={messages.charts.chartOrTable}>
            <button
              type="button"
              data-v="chart"
              aria-pressed={view === 'chart'}
              onClick={() => setView('chart')}
            >
              {messages.charts.chart}
            </button>
            <button
              type="button"
              data-v="table"
              aria-pressed={view === 'table'}
              onClick={() => setView('table')}
            >
              {messages.charts.table}
            </button>
          </div>
          {actions}
        </div>
      </div>
      <div className={view === 'chart' ? 'cv' : 'cv hidden'}>{chart}</div>
      <div className={view === 'table' ? 'ct' : 'ct hidden'}>{table}</div>
      {caption ? <figcaption>{caption}</figcaption> : null}
    </figure>
  );
}
