'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { useRouter } from 'next/navigation';

import type { CurrentUser } from '@/lib/auth/current-user';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import {
  devMockDashboardLayout,
} from '@/lib/dev-mock-dashboard';
import {
  SAMPLE_KPIS,
  SAMPLE_QUARTERS,
  SAMPLE_PERIOD_OPTIONS,
  SAMPLE_DEFAULT_PERIOD,
  SAMPLE_BUDGET_ITEMS,
  SAMPLE_BUDGET_TILES,
  SAMPLE_DETAIL_ROWS,
  SAMPLE_VARIANCE_SCALE,
  SAMPLE_BUDGET_SOURCE,
  type SampleMetric,
} from '@/lib/dashboard-sample';

import { Button } from '@/components/ui/button';
import { KpiCard, DashboardCard } from './kpi-card';
import { MetricDrawer } from './metric-drawer';
import { TrendsSection } from './trend-card';
import { VarianceCard } from './variance-card';
import { deltaFor, fmtValue } from '@/lib/chart-format';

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
  contract_version: number;
  kpi_codes: string[];
  charts: { chart_id: string; span: 'full' | 'half' }[];
  updated_at: string;
  version: number;
}

export interface DashboardScreenProps {
  user: CurrentUser;
  permissions: readonly string[];
}

/**
 * Convert one sample metric into a DashboardCard for the currently selected
 * period index. The sample window is `range` quarters ending at `periodIndex`.
 */
function sampleCard(metric: SampleMetric, periodIndex: number, range: number): DashboardCard {
  const start = Math.max(0, periodIndex - range + 1);
  const labels = SAMPLE_QUARTERS.slice(start, periodIndex + 1);
  const values = metric.values.slice(start, periodIndex + 1);
  const current = values[values.length - 1] ?? 0;
  const delta = deltaFor(metric.values, periodIndex, metric.type, metric.up);
  return {
    key: metric.id,
    label: metric.label,
    value: fmtValue(metric.type, current),
    units: metric.units,
    period: SAMPLE_QUARTERS[periodIndex]!,
    delta,
    stale: !!metric.stale,
    sources: metric.sources.map((s) => [s.document, s.detail]),
    series: { labels, values, type: metric.type },
    how: metric.how,
  };
}

export function DashboardScreen({ user, permissions }: DashboardScreenProps) {
  void user;
  void permissions;
  const router = useRouter();

  const [sampleMode, setSampleMode] = useState(false);
  const [kpis, setKpis] = useState<DashboardCard[]>([]);
  const [layout, setLayout] = useState<DashboardLayout | null>(null);
  const [loading, setLoading] = useState(true);
  const [documentsProcessing, setDocumentsProcessing] = useState(false);
  const [actionsUpload, setActionsUpload] = useState(false);
  const [staleWarning, setStaleWarning] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerCard, setDrawerCard] = useState<DashboardCard | null>(null);
  const [saveError, setSaveError] = useState<{ current_layout: DashboardLayout } | null>(null);
  const [periodIndex, setPeriodIndex] = useState(SAMPLE_DEFAULT_PERIOD);
  const [range, setRange] = useState(4);

  const autoRefreshSeconds = 30;
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const visibleKpis = useMemo(() => {
    if (sampleMode) return kpis;
    if (!layout) return kpis;
    const codes = new Set(layout.kpi_codes);
    return kpis.filter((k) => codes.has(k.key));
  }, [kpis, layout, sampleMode]);

  const anyStale = visibleKpis.some((k) => k.stale);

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
    setKpis(
      body.items.map((k) => ({
        key: k.kpi_code,
        label: k.kpi_code,
        value: k.value ?? '—',
        units: k.units,
        period: k.period,
        stale: k.computation_status !== 'computed',
        sources: k.source_citations.map((c) => [c, '']),
        series: undefined,
      })),
    );
    setDocumentsProcessing(body.documents_processing ?? false);
    setActionsUpload(body.actions?.upload ?? false);
    setSampleMode(false);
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

  const refresh = useCallback(async () => {
    try {
      await Promise.all([loadKpis(), loadLayout()]);
    } catch {
      // Live backend wins; only when `/kpis` fails do we seed from the
      // prototype's own sample figures (dev-only, never production). Layout
      // failure falls back to its dev mock so the Save layout / 409 flow
      // keeps working.
      const seededLayout = devMockDashboardLayout();
      if (seededLayout) setLayout(seededLayout);
      setSampleMode(true);
      setKpis(
        SAMPLE_KPIS.map((metric) => sampleCard(metric, periodIndex, range)),
      );
    } finally {
      setLoading(false);
    }
  }, [loadKpis, loadLayout, periodIndex, range]);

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

  const handleOpenDrawer = (card: DashboardCard) => {
    setDrawerCard(card);
    setDrawerOpen(true);
  };

  const saveLayout = useCallback(async () => {
    if (!layout) return;
    try {
      const response = await fetch(`${API_BASE_PATH}/dashboard/layout`, {
        method: 'PUT',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify({
          contract_version: 1,
          kpi_codes: layout.kpi_codes,
          charts: layout.charts,
          version: layout.version,
        }),
      });
      if (response.status === 409) {
        const body = (await response.json()) as {
          error: string;
          current_layout: DashboardLayout;
        };
        setSaveError(body);
        return;
      }
      if (!response.ok) throw new Error('failed');
      setSaveError(null);
    } catch {
      setSaveError(null);
    }
  }, [layout]);

  // Sample mode: full prototype body (controls, Trends, Budget).
  // API mode: API cards + layout chart links; no controls, no Trends/Budget.
  if (loading) {
    return (
      <div className="dscreen">
        <main className="mainc">
          <header className="pagebar">
            <div>
              <h1>{messages.dashboard.title}</h1>
              <p>{messages.dashboard.loading}</p>
            </div>
          </header>
          <div className="pbody">
            <div className="status" role="status" aria-live="polite">
              <div className="spin" aria-hidden="true" />
              {messages.dashboard.loadingFigures}
            </div>
            <div className="kpis">
              {Array(9).fill(null).map((_, i) => (
                <div key={i} className="sk-kpi" />
              ))}
            </div>
            <div className="grid2">
              <div className="sk-chart" />
              <div className="sk-chart" />
            </div>
          </div>
        </main>
      </div>
    );
  }

  if (sampleMode) {
    const showBudget = periodIndex === SAMPLE_DEFAULT_PERIOD;

    return (
      <div className="dscreen">
        <main className="mainc">
          <header className="pagebar">
            <div>
              <h1>{messages.dashboard.title}</h1>
              <p>{messages.dashboard.asOfSample(SAMPLE_QUARTERS[periodIndex]!)}</p>
            </div>
            <div className="ctl">
              <label className="sr" htmlFor="per">
                {messages.dashboard.period}
              </label>
              <select
                className="input"
                id="per"
                value={String(periodIndex)}
                onChange={(e) => setPeriodIndex(Number(e.target.value))}
              >
                {SAMPLE_PERIOD_OPTIONS.map((index) => (
                  <option key={String(index)} value={String(index)}>
                    {SAMPLE_QUARTERS[index]}
                  </option>
                ))}
              </select>
              <span className="chipc">{messages.dashboard.currency}</span>
              <div
                className="seg2"
                role="group"
                aria-label={messages.dashboard.timeRange}
              >
                <button
                  type="button"
                  data-r="4"
                  aria-pressed={range === 4}
                  onClick={() => setRange(4)}
                >
                  4Q
                </button>
                <button
                  type="button"
                  data-r="6"
                  aria-pressed={range === 6}
                  onClick={() => setRange(6)}
                >
                  6Q
                </button>
                <button
                  type="button"
                  data-r="8"
                  aria-pressed={range === 8}
                  onClick={() => setRange(8)}
                >
                  8Q
                </button>
              </div>
              <Button variant="secondary" onClick={saveLayout}>
                {messages.dashboard.saveLayout}
              </Button>
            </div>
          </header>
          <div className="pbody">
            <div className="notice warn">
              <svg className="i" aria-hidden="true">
                <use href="#sp" />
              </svg>
              <span>{messages.dashboard.warning}</span>
            </div>
            <div className="kpis">
              {visibleKpis.map((card) => (
                <KpiCard key={card.key} card={card} onOpen={handleOpenDrawer} />
              ))}
            </div>
            <TrendsSection periodIndex={periodIndex} range={range} />
            <h2 className="sec">{messages.dashboard.budgetVsActual}</h2>
            {showBudget ? (
              <VarianceCard
                tiles={SAMPLE_BUDGET_TILES}
                items={SAMPLE_BUDGET_ITEMS}
                detailRows={SAMPLE_DETAIL_ROWS}
                mx={SAMPLE_VARIANCE_SCALE}
                source={SAMPLE_BUDGET_SOURCE}
              />
            ) : (
              <div className="inf" role="status">
                <div>
                  <h2>{messages.dashboard.insufficientDataTitle}</h2>
                  <p>{messages.dashboard.insufficientDataBody}</p>
                </div>
              </div>
            )}
            {saveError && (
              <div
                role="alert"
                className="flex items-start gap-3 rounded-md bg-warning-subtle text-warning px-3 py-2.5 text-sm leading-5"
              >
                <div className="min-w-0">
                  {messages.dashboard.layoutChanged}
                </div>
              </div>
            )}
          </div>
        </main>
        {drawerOpen && drawerCard && (
          <MetricDrawer
            open={drawerOpen}
            card={drawerCard}
            onClose={() => setDrawerOpen(false)}
          />
        )}
      </div>
    );
  }

  // API mode: live backend cards + layout chart links.
  return (
    <div className="dscreen">
      <main className="mainc">
        <header className="pagebar">
          <div>
            <h1>{messages.dashboard.title}</h1>
            <p>{messages.dashboard.asOf(visibleKpis.at(-1)?.period ?? '')}</p>
          </div>
        </header>
        <div className="pbody">
          {staleWarning && (
            <div className="notice warn" role="alert">
              <svg className="i" aria-hidden="true">
                <use href="#sp" />
              </svg>
              <span>{staleWarning}</span>
            </div>
          )}
          {saveError && (
            <div className="notice warn" role="alert">
              <svg className="i" aria-hidden="true">
                <use href="#sp" />
              </svg>
              <span>{messages.dashboard.layoutChanged}</span>
            </div>
          )}
          {/* KPI Grid */}
          <div className="kpis">
            {visibleKpis.map((kpi) => (
              <KpiCard key={kpi.key} card={kpi} onOpen={handleOpenDrawer} />
            ))}
            {visibleKpis.length === 0 && !loading && (
              <div className="inf" role="status">
                <div>
                  {documentsProcessing ? (
                    <div>
                      <h2>{messages.dashboard.figuresPreparing}</h2>
                    </div>
                  ) : actionsUpload ? (
                    <div>
                      <h2>{messages.dashboard.noFigures}</h2>
                      <a href="/upload" className="btn btn-primary">
                        {messages.dashboard.uploadDocument}
                      </a>
                    </div>
                  ) : (
                    <div>
                      <h2>{messages.dashboard.noFigures}</h2>
                      <p>{messages.dashboard.askFinanceTeam}</p>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
          {/* Charts from layout */}
          {layout && layout.charts.length > 0 && (
            <div className="grid2">
              {layout.charts.map((chart) => (
                <a
                  key={chart.chart_id}
                  href={`/charts?chart_id=${encodeURIComponent(chart.chart_id)}`}
                  className="card cursor-pointer block"
                  onClick={(e) => {
                    e.preventDefault();
                    router.push(`/charts?chart_id=${encodeURIComponent(chart.chart_id)}`);
                  }}
                >
                  <div className="sec">{chart.chart_id}</div>
                  <div className="text-muted text-sm">{chart.span}</div>
                </a>
              ))}
            </div>
          )}
          {saveError && (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-md bg-warning-subtle text-warning px-3 py-2.5 text-sm leading-5"
            >
              <div className="min-w-0">
                {messages.dashboard.layoutChanged}
              </div>
            </div>
          )}
        </div>
      </main>
      {drawerOpen && drawerCard && (
        <MetricDrawer
          open={drawerOpen}
          card={drawerCard}
          onClose={() => setDrawerOpen(false)}
        />
      )}
    </div>
  );
}
