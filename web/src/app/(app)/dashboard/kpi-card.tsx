'use client';

import { Spark } from '@/components/chart-figures';
import { messages } from '@/lib/messages';

import { Badge } from './kpi-badge';

/**
 * One row of the dashboard: a KPI card, and the same figure the metric drawer
 * opens for. Sample mode fills it from `dashboard-sample`; a live backend
 * fills it from `/kpis`.
 */
export interface DashboardCard {
  key: string;
  label: string;
  /** Formatted display value, e.g. `4,820.5` or `37.8%`. */
  value: string;
  /** Raw units, e.g. `USD thousands` (the card appends the period). */
  units: string;
  period: string;
  /** Server- or sample-supplied change; absent when the API sends none. */
  delta?: { text: string; good: boolean; down: boolean };
  /** The figure may still move. */
  stale: boolean;
  sources: readonly (readonly [string, string])[];
  /** Quarters behind the sparkline and the drawer's chart, oldest first. */
  series?: {
    labels: readonly string[];
    values: readonly number[];
    type: 'usdk' | 'pct' | 'days' | 'months';
  };
  how?: string;
}

export interface KpiCardProps {
  card: DashboardCard;
  onOpen: (card: DashboardCard) => void;
}

/**
 * Single KPI card matching prototype `.kpi / .kl / .kv / .ku / .kd / .ks`.
 * Clicking it opens the metric drawer.
 */
export function KpiCard({ card, onOpen }: KpiCardProps) {
  const previousQuarter = card.series?.labels.at(-2);

  return (
    <button
      type="button"
      className="kpi"
      aria-label={`${card.label}, ${card.value}, ${card.units}, ${card.period}. Open details.`}
      onClick={() => onOpen(card)}
    >
      <div className="kl">{card.label}</div>
      {card.stale ? (
        <span className="badge warn" style={{ alignSelf: 'flex-start' }}>
          {messages.dashboard.stale}
        </span>
      ) : null}
      <div className="kv">{card.value}</div>
      <div className="ku">
        {card.units}, {card.period}
      </div>
      {card.delta ? (
        <div className="kd">
          <Badge tone={card.delta.good ? 'ok' : 'bad'} direction={card.delta.down ? 'down' : 'up'}>
            {card.delta.text}
          </Badge>
          {previousQuarter ? messages.dashboard.vsPrevious(previousQuarter) : null}
        </div>
      ) : null}
      <div className="ks">
        {card.series ? <Spark values={card.series.values} /> : null}
        <span>{messages.dashboard.sources(card.sources.length)}</span>
      </div>
    </button>
  );
}
