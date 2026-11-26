'use client';

import { messages } from '@/lib/messages';

interface VarianceRow {
  name: string;
  actual: string | null;
  budget: string | null;
  variance: string | null;
  favourable: boolean;
}

/**
 * Variance card matching prototype `.vlist` / `.vr` / `.vt` / `.vv` / `.vax`.
 * Budget vs actual table with centered zero line.
 */
export function VarianceCard({
  rows = [
    { name: 'Revenue', actual: '4,200', budget: '4,000', variance: '200', favourable: true },
    { name: 'Expenses', actual: '3,100', budget: '3,200', variance: '100', favourable: true },
    { name: 'Profit', actual: '1,100', budget: '800', variance: '300', favourable: true },
  ],
}: { rows?: VarianceRow[] } = {}) {
  return (
    <div className="card">
      <h3 className="sec">{messages.dashboard.varianceToBudget}</h3>
      <p className="text-sm text-muted">{messages.dashboard.varianceSub}</p>
      <ul className="vlist">
        {rows.map((row, i) => (
          <li key={i} className="vr">
            <div className="vl">
              <b>{row.name}</b>
              <span>
                {row.actual !== null ? `$${row.actual}` : '—'}
              </span>
            </div>
            <div className="vt">
              <div className="vb w-1/2" />
            </div>
            <div className="vv">
              {row.variance !== null
                ? `${Number(row.variance) > 0 ? '+' : ''}${row.variance}`
                : '—'}
            </div>
          </li>
        ))}
      </ul>
      <div className="vax">
        <div className="vax2">
          <em>Actual</em>
          <em>Variance</em>
        </div>
      </div>
    </div>
  );
}
