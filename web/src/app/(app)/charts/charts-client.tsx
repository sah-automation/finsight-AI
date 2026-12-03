'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';

import { useSearchParams } from 'next/navigation';

import type { CurrentUser } from '@/lib/auth/current-user';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import {
  SAMPLE_BREAKDOWNS,
  SAMPLE_DEFAULT_BREAKDOWN,
  SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX,
  SAMPLE_DEFAULT_CHART_ID,
  SAMPLE_DEFAULT_METRIC,
  SAMPLE_DEFAULT_PERIOD_CHECKED,
  SAMPLE_DEFAULT_PERIOD_COUNT,
  SAMPLE_METRICS,
  SAMPLE_PERIODS,
  SAMPLE_QUARTERS,
  type SampleMetric,
  type SampleMetricType,
} from '@/lib/charts-sample';
import { fmtWithUnit, num } from '@/lib/chart-format';

import { ChartBuilder, type BuildConfig } from './chart-builder';
import { ChartOutput } from './chart-output';

export interface ChartsScreenProps {
  user: CurrentUser;
  permissions: readonly string[];
}

interface Figure {
  chartId: string;
  title: string;
  sub: string;
  caption: string;
  summary: string;
  labels: readonly string[];
  values: readonly number[];
  formatType: SampleMetricType;
  seriesType: 'trend_line' | 'comparison_bar' | 'breakdown_bar';
  tableHead: readonly string[];
  tableRows: readonly (readonly string[])[];
  exportMeta: {
    chartId: string;
    companyName: string;
    companySlug: string;
    generatedAt: string;
    periodRange: string;
    currency: string;
    units: string;
    sources: readonly { title: string; version: string }[];
  };
  reason: string | null;
}

interface ApiChartBody {
  chart_id: string;
  labels: string[];
  datasets: Array<{
    label: string;
    units: string;
    currency: string;
    series_type: string;
    data: (string | null)[];
  }>;
  export: {
    company_name: string;
    company_slug: string;
    generated_at: string;
    period_range: string;
    currency: string;
    units: string;
    source_document_list: string[];
  };
  reason: string | null;
}

const DEFAULT_CONFIG: BuildConfig = {
  chart_type: 'trend_line',
  metric: SAMPLE_DEFAULT_METRIC,
  periods: SAMPLE_DEFAULT_PERIOD_COUNT,
  comparePeriods: [...SAMPLE_DEFAULT_PERIOD_CHECKED],
  breakdownKey: SAMPLE_DEFAULT_BREAKDOWN,
  breakdownPeriodIndex: SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX,
};

// Quarter index behind each comparison-period position (prototype charts.html:
// Q3 2026->7, Q2 2026->6, Q1 2026->5, Q3 2025->3).
const Q_INDEX_BY_POSITION = [7, 6, 5, 3];

function fmtValue(type: SampleMetricType, value: number): string {
  if (type === 'pct') return `${num(value, 1)}%`;
  if (type === 'days') return `${num(value, 0)} days`;
  if (type === 'months') return `${num(value, 1)} months`;
  return num(value, 1);
}

function parseValue(value: string | null): number | null {
  if (value == null) return null;
  const parsed = Number(value.replace(/,/g, ''));
  return Number.isFinite(parsed) ? parsed : null;
}

function trendFigure(
  chartId: string,
  metric: SampleMetric,
  labels: readonly string[],
  values: readonly number[],
  generatedAt: string,
  companySlug: string,
): Figure {
  const first = fmtValue(metric.type, values[0]!);
  const last = fmtValue(metric.type, values[values.length - 1]!);
  const title = messages.charts.trendTitle(metric.label);
  const summary = messages.charts.trendSummary(
    metric.label,
    first,
    labels[0]!,
    last,
    labels[labels.length - 1]!,
  );
  return {
    chartId,
    title,
    sub: metric.unit,
    caption: `Source: ${metric.source.document}, ${metric.source.detail}.`,
    summary,
    labels,
    values,
    formatType: metric.type,
    seriesType: 'trend_line',
    tableHead: ['Quarter', metric.label],
    tableRows: labels.map((label, i) => [
      label,
      fmtWithUnit(metric.type, values[i]!),
    ]),
    exportMeta: {
      chartId,
      companyName: 'Test Company',
      companySlug,
      generatedAt,
      periodRange: `${labels[0]} – ${labels[labels.length - 1]}`,
      currency: metric.currency,
      units: metric.unit,
      sources: [{ title: metric.source.document, version: metric.source.detail }],
    },
    reason: null,
  };
}

function comparisonFigure(
  chartId: string,
  metric: SampleMetric,
  labels: string[],
  values: readonly number[],
  generatedAt: string,
  companySlug: string,
): Figure {
  const title = messages.charts.comparisonTitle(metric.label);
  const summary = messages.charts.comparisonSummary(
    metric.label,
    labels,
    values.map((v) => fmtValue(metric.type, v)),
  );
  return {
    chartId,
    title,
    sub: metric.unit,
    caption: `Source: ${metric.source.document}, ${metric.source.detail}.`,
    summary,
    labels,
    values,
    formatType: metric.type,
    seriesType: 'comparison_bar',
    tableHead: ['Period', metric.label],
    tableRows: labels.map((label, i) => [
      label,
      fmtWithUnit(metric.type, values[i]!),
    ]),
    exportMeta: {
      chartId,
      companyName: 'Test Company',
      companySlug,
      generatedAt,
      periodRange: `${labels[0]} – ${labels[labels.length - 1]}`,
      currency: metric.currency,
      units: metric.unit,
      sources: [{ title: metric.source.document, version: metric.source.detail }],
    },
    reason: null,
  };
}

export function ChartsScreen({ user, permissions }: ChartsScreenProps) {
  void user;
  const searchParams = useSearchParams();
  const chartIdFromUrl = searchParams.get('chart_id');
  const canExport = permissions.includes('chart_export');
  const demoMode = !chartIdFromUrl;

  const [buildConfig, setBuildConfig] = useState<BuildConfig>(DEFAULT_CONFIG);
  const [figure, setFigure] = useState<Figure | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** Build a figure from the seeded sample data (demo mode, no backend). */
  const buildDemoFigure = useCallback(
    (config: BuildConfig): Figure => {
      const now = new Date().toISOString();
      const opaqueSlug = crypto.randomUUID?.().replace(/-/g, '').slice(0, 12);

      if (config.chart_type === 'trend_line') {
        const metric = SAMPLE_METRICS[config.metric]!;
        const n = config.periods;
        const start = SAMPLE_QUARTERS.length - n;
        const labels = SAMPLE_QUARTERS.slice(start);
        const values = metric.values.slice(start);
        return trendFigure(
          SAMPLE_DEFAULT_CHART_ID,
          metric,
          labels,
          values,
          now,
          opaqueSlug,
        );
      }

      if (config.chart_type === 'comparison_bar') {
        const metric = SAMPLE_METRICS[config.metric]!;
        const qIndices = config.comparePeriods
          .map((p) => Q_INDEX_BY_POSITION[p])
          .filter((i): i is number => i != null)
          .sort((a, b) => a - b);
        const labels = qIndices.map((i) => SAMPLE_QUARTERS[i]!);
        const values = qIndices.map((i) => metric.values[i]!);
        return comparisonFigure(
          'cash_flow_comparison',
          metric,
          labels,
          values,
          now,
          opaqueSlug,
        );
      }

      // breakdown_bar
      const breakdown =
        SAMPLE_BREAKDOWNS[config.breakdownKey ?? SAMPLE_DEFAULT_BREAKDOWN]!;
      const periodIndex =
        config.breakdownPeriodIndex ?? SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX;
      const periodData = breakdown.periods[periodIndex]!;
      const periodLabel =
        periodIndex === SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX
          ? SAMPLE_PERIODS[0]
          : SAMPLE_PERIODS[1];
      const items = periodData.items;
      const labels = items.map((item) => item.label);
      const values = items.map((item) => item.value);
      const title = messages.charts.breakdownTitle(breakdown.name, periodLabel);
      const summary = messages.charts.breakdownSummary(
        breakdown.name,
        periodLabel,
        items.map((item) => `${item.label} ${item.text}`),
      );
      return {
        chartId: 'revenue_breakdown',
        title,
        sub: messages.charts.breakdownSub,
        caption: `Source: ${breakdown.source.document}, ${breakdown.source.detail}.`,
        summary,
        labels,
        values,
        formatType: 'usdk',
        seriesType: 'breakdown_bar',
        tableHead: ['Item', 'USD thousands', 'Share'],
        tableRows: items.map((item, i) => [
          item.label,
          fmtWithUnit('usdk', item.value),
          `${periodData.shares[i] ?? 0}%`,
        ]),
        exportMeta: {
          chartId: 'revenue_breakdown',
          companyName: 'Test Company',
          companySlug: opaqueSlug,
          generatedAt: now,
          periodRange: periodLabel,
          currency: 'USD',
          units: 'USD thousands',
          sources: [
            { title: breakdown.source.document, version: breakdown.source.detail },
          ],
        },
        reason: null,
      };
    },
    [],
  );

  const buildApiFigure = useCallback((body: ApiChartBody): Figure => {
    const dataset = body.datasets[0];
    const labels = body.labels;
    const values = (dataset?.data ?? []).map(parseValue);
    const valid = labels
      .map((l, i) => ({ label: l, value: values[i] }))
      .filter((v) => v.value !== null);
    const chartLabels = valid.map((v) => v.label);
    const chartValues = valid.map((v) => v.value!);
    const formatType: SampleMetricType = /days/i.test(dataset?.units ?? '')
      ? 'days'
      : /%/i.test(dataset?.units ?? '')
        ? 'pct'
        : 'usdk';
    const first = fmtValue(formatType, chartValues[0] ?? 0);
    const last = fmtValue(
      formatType,
      chartValues[chartValues.length - 1] ?? 0,
    );
    const sources = (body.export.source_document_list ?? []).map((title) => ({
      title,
      version: '',
    }));
    return {
      chartId: body.chart_id,
      title: dataset?.label ?? body.chart_id.replace(/_/g, ' '),
      sub: dataset?.units ?? body.export.units,
      caption: `Source: ${sources
        .map((s) => `${s.title}, ${s.version}`)
        .join('; ')}.`,
      summary: `${dataset?.label ?? body.chart_id} went from ${first} in ${chartLabels[0]} to ${last} in ${chartLabels[chartLabels.length - 1]}.`,
      labels: chartLabels,
      values: chartValues,
      formatType,
      seriesType: 'trend_line',
      tableHead: ['Period', dataset?.label ?? 'Value'],
      tableRows: chartLabels.map((label, i) => [
        label,
        fmtWithUnit(formatType, chartValues[i]!),
      ]),
      exportMeta: {
        chartId: body.chart_id,
        companyName: body.export.company_name,
        companySlug: body.export.company_slug,
        generatedAt: body.export.generated_at,
        periodRange: body.export.period_range,
        currency: body.export.currency,
        units: body.export.units,
        sources,
      },
      reason: body.reason,
    };
  }, []);

  const loadChart = useCallback(
    async (chartId: string) => {
      setLoading(true);
      setError(null);
      try {
        const response = await fetch(`${API_BASE_PATH}/charts/${chartId}`, {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        });
        if (!response.ok) {
          throw new Error(`charts API returned ${response.status}`);
        }
        const body = (await response.json()) as ApiChartBody;
        setFigure(buildApiFigure(body));
      } catch {
        setError(messages.charts.error);
        console.error('charts API request failed');
      } finally {
        setLoading(false);
      }
    },
    [buildApiFigure],
  );

  // API mode: load the chart on mount / when chart_id changes.
  useEffect(() => {
    if (!demoMode && chartIdFromUrl && !figure && !loading && !error) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      void loadChart(chartIdFromUrl);
    }
  }, [demoMode, chartIdFromUrl, figure, loading, error, loadChart]);

  const onBuild = useCallback(
    (config: BuildConfig) => {
      setBuildConfig(config);
      if (demoMode) {
        setFigure(buildDemoFigure(config));
      } else {
        void loadChart(chartIdFromUrl!);
      }
    },
    [demoMode, chartIdFromUrl, loadChart, buildDemoFigure],
  );

  // Memoised so the demo figure isn't recomputed (and new objects allocated)
  // on every render — only when the builder config changes.
  const currentFigure = useMemo(
    () => demoMode ? buildDemoFigure(buildConfig) : figure,
    [demoMode, buildConfig, buildDemoFigure, figure],
  );

  if (loading) {
    return (
      <>
        <header className="pagebar">
          <div>
            <h1>{messages.charts.title}</h1>
            <p>{messages.charts.loading}</p>
          </div>
        </header>
        <div className="pbody">
          <div className="empty">
            <p className="text-muted">{messages.charts.loading}</p>
          </div>
        </div>
      </>
    );
  }

  if (error) {
    return (
      <>
        <header className="pagebar">
          <div>
            <h1>{messages.charts.title}</h1>
            <p>{messages.charts.subtitle}</p>
          </div>
        </header>
        <div className="pbody">
          <div className="empty">
            <p className="text-negative">{error}</p>
          </div>
        </div>
      </>
    );
  }

  const isGuarded =
    demoMode &&
    buildConfig.chart_type === 'comparison_bar' &&
    buildConfig.comparePeriods.length < 2;
  if (!currentFigure) {
    return null;
  }
  const sampleTag = demoMode ? ` ${messages.charts.sampleDataTag}` : '';

  return (
    <>
      <header className="pagebar">
        <div>
          <h1>{messages.charts.title}</h1>
          <p>{messages.charts.subtitle}{sampleTag}</p>
        </div>
      </header>
      <div className="pbody">
        <div className="lay">
          <section className="charts-panel">
            <ChartBuilder onBuild={onBuild} />
          </section>
          <main className="out">
            <ChartOutput
              title={currentFigure.title}
              sub={currentFigure.sub}
              caption={currentFigure.caption}
              summary={currentFigure.summary}
              labels={currentFigure.labels}
              values={currentFigure.values}
              formatType={currentFigure.formatType}
              seriesType={currentFigure.seriesType}
              tableHead={currentFigure.tableHead}
              tableRows={currentFigure.tableRows}
              canExport={canExport}
              exportMeta={currentFigure.exportMeta}
              guard={isGuarded
                ? {
                    reason: messages.charts.chooseAtLeastTwo,
                    hint: messages.charts.useTheList,
                  }
                : undefined}
            />
            {currentFigure.reason && (
              <p className="sumt">{currentFigure.reason}</p>
            )}
          </main>
        </div>
      </div>
    </>
  );
}
