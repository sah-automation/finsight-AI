'use client';

import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

import { Badge } from './kpi-badge';

interface KpiCardProps {
  kpi: {
    kpi_code: string;
    period: string;
    value: string | null;
    units: string;
    currency: string;
    computation_status: 'computed' | 'estimated' | 'needs_review';
    source_citations: string[];
  };
  onOpenDrawer: (kpi: {
    kpi_code: string;
    period: string;
    value: string | null;
    units: string;
    currency: string;
    computation_status: 'computed' | 'estimated' | 'needs_review';
    source_citations: string[];
  }) => void;
}

/**
 * Single KPI card matching prototype .kpi / .kl / .kv / .ku / .kd / .ks.
 * Clicking the value opens the metric drawer.
 */
export function KpiCard({ kpi, onOpenDrawer }: KpiCardProps) {
  const formattedValue =
    kpi.value !== null && kpi.value !== ''
      ? `${kpi.currency} ${Number(kpi.value).toLocaleString(undefined, {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })}`
      : '—';

  return (
    <article
      className={cn(
        'kpi group cursor-pointer',
        'hover:border-border-strong hover:bg-surface-hover',
      )}
      onClick={() => onOpenDrawer(kpi)}
    >
      <div className="kl">
        {kpi.kpi_code}
        <Badge status={kpi.computation_status} />
      </div>
      <div className="kv">{formattedValue}</div>
      <div className="ku">{kpi.units}</div>
      <div className="kd">
        <span>{messages.dashboard.period}</span>
        <span>{kpi.period}</span>
      </div>
      <div className="ks">
        <span>{messages.dashboard.sources(kpi.source_citations.length)}</span>
        <span
          className="act"
          title={messages.dashboard.askAboutThisMetric}
        >
          {messages.dashboard.askAboutThisMetric}
        </span>
      </div>
    </article>
  );
}
