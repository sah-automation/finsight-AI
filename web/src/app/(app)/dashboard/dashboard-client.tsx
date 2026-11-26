'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { devMockDashboardLayout, devMockFingerprints, devMockKpis } from '@/lib/dev-mock-dashboard';

import { KpiCard } from './kpi-card';
import { MetricDrawer } from './metric-drawer';
import { TrendCard } from './trend-card';
import { VarianceCard } from './variance-card';

interface KpiRow {
  kpi_code: string;
  period: string;
  value: string | null;
  units: string;
  currency: string;
  computation_status: 'computed' | 'estimated' | 'needs_review';
  source_citations: string[];
}

export interface DashboardLayout {
  kpi_codes: string[];
  charts: { chart_id: string; span: 'full' | 'half' }[];
  version: number;
}

interface FingerprintsResponse {
  charts: Record<string, string>;
}

export interface DashboardScreenProps {
  user: CurrentUser;
  permissions: readonly string[];
}

export function DashboardScreen({ user, permissions }: DashboardScreenProps) {
  void user;
  void permissions;
  const [kpis, setKpis] = useState<KpiRow[]>([]);
  const [layout, setLayout] = useState<DashboardLayout | null>(null);
  const [fingerprints, setFingerprints] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [staleWarning, setStaleWarning] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerKpi, setDrawerKpi] = useState<KpiRow | null>(null);

  const autoRefreshSeconds = 30; // dashboard.auto_refresh_seconds
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const visibleKpis = useMemo(() => {
    if (!layout) return kpis;
    const codes = new Set(layout.kpi_codes);
    return kpis.filter((k) => codes.has(k.kpi_code));
  }, [kpis, layout]);

  const anyStale = visibleKpis.some(
    (k) => k.computation_status === 'estimated' || k.computation_status === 'needs_review',
  );

  const loadKpis = useCallback(async () => {
    const response = await fetch(`${API_BASE_PATH}/kpis`, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) throw new Error('failed');
    const body = (await response.json()) as {
      contract_version: number;
      documents_processing: boolean;
      items: KpiRow[];
      actions: { upload: boolean };
      next_cursor: string | null;
    };
    setKpis(body.items);
    return body;
  }, []);

  const loadLayout = useCallback(async () => {
    const response = await fetch(`${API_BASE_PATH}/dashboard/layout`, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) throw new Error('failed');
    const body = (await response.json()) as DashboardLayout;
    setLayout(body);
    return body;
  }, []);

  const loadFingerprints = useCallback(async () => {
    const response = await fetch(`${API_BASE_PATH}/dashboard/fingerprints`, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) throw new Error('failed');
    const body = (await response.json()) as FingerprintsResponse;
    setFingerprints(body.charts);
  }, []);

  const refresh = useCallback(async () => {
    try {
      await Promise.all([loadKpis(), loadLayout(), loadFingerprints()]);
    } catch {
      const seededKpis = devMockKpis();
      const seededLayout = devMockDashboardLayout();
      const seededFingerprints = devMockFingerprints();
      if (seededKpis) setKpis(seededKpis);
      if (seededLayout) setLayout(seededLayout);
      if (seededFingerprints) setFingerprints(seededFingerprints);
    } finally {
      setLoading(false);
    }
  }, [loadKpis, loadLayout, loadFingerprints]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
    pollTimerRef.current = setInterval(() => {
      void refresh();
    }, autoRefreshSeconds * 1000);
    return () => {
      if (pollTimerRef.current) clearInterval(pollTimerRef.current);
    };
  }, [refresh]);

  // Pause polling when tab is hidden
  useEffect(() => {
    const onVisibilityChange = () => {
      if (document.hidden) {
        if (pollTimerRef.current) clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      } else if (!pollTimerRef.current) {
        pollTimerRef.current = setInterval(() => {
          void refresh();
        }, autoRefreshSeconds * 1000);
      }
    };
    addEventListener('visibilitychange', onVisibilityChange);
    return () => removeEventListener('visibilitychange', onVisibilityChange);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Top warning when any visible chart stale
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setStaleWarning(anyStale && !loading ? messages.dashboard.warning : null);
  }, [anyStale, loading]);

  const handleOpenDrawer = (kpi: KpiRow) => {
    setDrawerKpi(kpi);
    setDrawerOpen(true);
  };

  return (
    <div className="space-y-6 px-4 pb-6 sm:px-6 shell:px-8 shell:py-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight text-primary">
            {messages.dashboard.title}
          </h1>
          <p className="text-sm text-muted mt-1">
            {messages.dashboard.asOf(new Date().toLocaleDateString(undefined, {
              month: 'short',
              year: 'numeric',
            }))}
          </p>
        </div>
      </header>

      {staleWarning && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-md bg-warning-subtle text-warning px-3 py-2.5 text-sm leading-5"
        >
          <svg aria-hidden="true" className="mt-0.5 size-4 shrink-0" strokeWidth={1.5}>
            <path d="M13 16h-1l-4-10H4l4 10h2.5Z" fill="currentColor" />
            <circle cx="13" cy="16" r="1" fill="currentColor" />
          </svg>
          <div className="min-w-0">{staleWarning}</div>
        </div>
      )}

      {/* KPI Grid */}
      <div className="kpis">
        {visibleKpis.map((kpi) => (
          <KpiCard key={kpi.kpi_code} kpi={kpi} onOpenDrawer={handleOpenDrawer} />
        ))}
        {visibleKpis.length === 0 && loading && (
          <div className="kpi">
            <div className="kl">{messages.dashboard.noFigures}</div>
          </div>
        )}
      </div>

      {/* Trend cards row */}
      <div className="grid2">
        <TrendCard />
        <TrendCard />
      </div>

      {/* Variance card */}
      <VarianceCard />

      {/* Metric drawer */}
      {drawerOpen && drawerKpi && (
        <MetricDrawer
          open={drawerOpen}
          kpi={drawerKpi}
          onClose={() => setDrawerOpen(false)}
          fingerprints={fingerprints}
        />
      )}
    </div>
  );
}
