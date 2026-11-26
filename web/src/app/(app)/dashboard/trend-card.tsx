'use client';

import { messages } from '@/lib/messages';

/**
 * Trend card matching prototype `.seg2` / `.bts` / `.bt` / `.bv`.
 * Shows a comparative trend figure with sparkline-style mini chart.
 */
interface TrendCardProps {
  label?: string;
  value?: string;
  subtitle?: string;
}

export function TrendCard({
  label = messages.dashboard.trends,
  value,
  subtitle,
}: TrendCardProps) {
  return (
    <div className="card">
      <div className="seg2">
        <button className="bt active">{label}</button>
        <button className="bt">{messages.dashboard.budgetVsActual}</button>
      </div>
      <div className="bts">
        <div className="bt">
          <div className="bv">{value ?? '—'}</div>
          <div className="text-xs text-muted">{subtitle ?? ''}</div>
        </div>
      </div>
    </div>
  );
}
