'use client';

import { useSyncExternalStore, useState, type ReactNode } from 'react';

import { messages } from '@/lib/messages';

import { fmtTick, fmtWithUnit, shortQuarter } from './fc';

/**
 * The prototype's SVG chart helpers (`prototype/charts.js` → `FC`), ported to
 * React. The charts are drawn from the API's figures — this module only
 * shapes them, it never computes a value the server did not send.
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

  const grid = [0, 1, 2, 3].map((i) => {
    const tick = y0 + ((y1 - y0) * i) / 3;
    return (
      <g key={i}>
        <line
          x1={left}
          x2={w - right}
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
  });

  const points = values.map((value, i) => `${x(i)},${y(value)}`).join(' ');

  return (
    <svg
      viewBox={`0 0 ${w} ${CHART_HEIGHT}`}
      width={w}
      height={CHART_HEIGHT}
      role="img"
      aria-label={ariaLabel}
      style={{ width: '100%', height: 'auto' }}
    >
      {grid}
      <polyline
        points={points}
        fill="none"
        stroke="var(--accent)"
        strokeWidth={2}
      />
      {values.map((value, i) => {
        const last = i === values.length - 1;
        const showValue = !narrow || values.length <= 5 || (values.length - 1 - i) % 2 === 0;
        return (
          <g key={i}>
            <circle
              cx={x(i)}
              cy={y(value)}
              r={last ? 5 : 3.5}
              fill={last ? 'var(--accent)' : 'var(--bg-surface)'}
              stroke="var(--accent)"
              strokeWidth={2}
            />
            {showValue && (
              <text
                x={x(i)}
                y={y(value) - 12}
                textAnchor="middle"
                fontSize={12}
                fontWeight={600}
                fill="var(--text-primary)"
              >
                {fmtWithUnit(type, value)}
              </text>
            )}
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
    <div className="fig">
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
}

/** Prototype `FC.card` — a figure with a Chart/Table toggle. */
export function FigureCard({ title, sub, chart, table, caption }: FigureCardProps) {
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
        </div>
      </div>
      <div className={view === 'chart' ? 'cv' : 'cv hidden'}>{chart}</div>
      <div className={view === 'table' ? 'ct' : 'ct hidden'}>{table}</div>
      {caption ? <figcaption>{caption}</figcaption> : null}
    </figure>
  );
}
