'use client';

import { useCallback, useEffect, useState } from 'react';

import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';

/**
 * 480px metric drawer that slides in from the right.
 * Shows detail for a single KPI: trend chart, table fallback, source caption.
 */
interface MetricDrawerProps {
  open: boolean;
  kpi: {
    kpi_code: string;
    period: string;
    value: string | null;
    units: string;
    currency: string;
    computation_status: 'computed' | 'estimated' | 'needs_review';
    source_citations: string[];
  };
  onClose: () => void;
  fingerprints: Record<string, string>;
}

export function MetricDrawer({ open, kpi, onClose, fingerprints }: MetricDrawerProps) {
  const [detail, setDetail] = useState<{
    labels: string[];
    values: number[];
  } | null>(null);
  const [loading, setLoading] = useState(false);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch(
        `${API_BASE_PATH}/kpis/${kpi.kpi_code}?period=${encodeURIComponent(kpi.period)}`,
        {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        },
      );
      if (!response.ok) throw new Error('failed');
      const body = (await response.json()) as {
        labels: string[];
        values: number[];
      };
      setDetail(body);
    } catch {
      // Fall back to showing just the KPI value
    } finally {
      setLoading(false);
    }
  }, [kpi.kpi_code, kpi.period]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (open) void loadDetail();
  }, [open, loadDetail]);

  if (!open) return null;

  void fingerprints;

  return (
    <div
      className="fixed inset-0 z-50"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="scrim" onClick={onClose} />
      <aside className="drawer open" aria-label="Metric detail">
        <div className="dh">
          <button
            className="ib"
            onClick={onClose}
            aria-label="Close details"
          >
            {messages.dashboard.closeDetails}
          </button>
          <h2 className="text-lg font-semibold">{kpi.kpi_code}</h2>
          <p className="text-sm text-muted">{kpi.period}</p>
        </div>
        <div className="db">
          {loading ? (
            <div className="h-32 rounded-md bg-subtle" />
          ) : (
            <>
              <div className="kpi">
                <div className="kv">
                  {kpi.value !== null ? `${kpi.currency} ${kpi.value}` : '—'}
                </div>
                <div className="ku">{kpi.units}</div>
              </div>
              {detail && (
                <div className="mt-6">
                  <svg
                    className="w-full h-40"
                    viewBox="0 0 600 200"
                    preserveAspectRatio="none"
                  >
                    <polyline
                      points={detail.labels
                        .map((_, i) => {
                          const x = (i / Math.max(detail.labels.length - 1, 1)) * 600;
                          const y =
                            200 - ((detail.values[i] ?? 0) / 1000) * 150;
                          return `${x},${y}`;
                        })
                        .join(' ')}
                      fill="none"
                      stroke="var(--accent)"
                      strokeWidth="2"
                    />
                  </svg>
                  <div className="mt-3 flex justify-between text-xs text-muted">
                    {detail.labels.map((l) => (
                      <span key={l}>{l}</span>
                    ))}
                  </div>
                </div>
              )}
              <div className="mt-6 fig">
                <table>
                  <thead>
                    <tr>
                      <th>{messages.dashboard.columns.item}</th>
                      <th className="r">{messages.dashboard.columns.actual}</th>
                      <th className="r">{messages.dashboard.columns.budget}</th>
                      <th className="r">{messages.dashboard.columns.variance}</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>{kpi.kpi_code}</td>
                      <td className="r">{kpi.value !== null ? `$${kpi.value}` : '—'}</td>
                      <td className="r">—</td>
                      <td className="r">—</td>
                    </tr>
                  </tbody>
                </table>
                <figcaption>{messages.dashboard.columns.result}</figcaption>
              </div>
              <div className="mt-4 srcl">
                <p className="text-xs text-muted">{messages.dashboard.source}</p>
                <ul>
                  {kpi.source_citations.map((c, i) => (
                    <li key={i} className="text-sm text-muted">
                      {c}
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
        <div className="df">
          <span className="text-xs text-muted">
            {messages.dashboard.asOf(kpi.period)}
          </span>
        </div>
      </aside>
    </div>
  );
}
