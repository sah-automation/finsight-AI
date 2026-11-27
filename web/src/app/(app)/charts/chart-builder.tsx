'use client';

import React, { useCallback, useRef, useState } from 'react';

import { messages } from '@/lib/messages';

import { SAMPLE_METRICS } from '@/lib/charts-sample';

export type ChartKind = 'trend_line' | 'comparison_bar' | 'breakdown_bar';

export interface BuildConfig {
  chart_type: ChartKind;
  /** Short metric key (option value), e.g. `rev`. */
  metric: string;
  /** Trend: number of quarters (4 | 6 | 8). */
  periods: number;
  /** Comparison: selected quarter indices into SAMPLE_PERIODS. */
  comparePeriods: number[];
  /** Breakdown: category key, or null. */
  breakdownKey: string | null;
  /** Breakdown: 0 = Q2 2026, 1 = Q3 2026. */
  breakdownPeriodIndex: number | null;
}

const CHART_KINDS: Array<{ kind: ChartKind; label: string }> = [
  { kind: 'trend_line', label: messages.charts.trend },
  { kind: 'comparison_bar', label: messages.charts.comparison },
  { kind: 'breakdown_bar', label: messages.charts.breakdown },
];

const COMPARE_PERIODS = ['Q3 2026', 'Q2 2026', 'Q1 2026', 'Q3 2025'];

const DEFAULT_CONFIG: BuildConfig = {
  chart_type: 'trend_line',
  metric: 'rev',
  periods: 4,
  comparePeriods: [0, 1],
  breakdownKey: 'cogs',
  breakdownPeriodIndex: 1,
};

interface ChartBuilderProps {
  onBuild: (config: BuildConfig) => void;
}

export function ChartBuilder({ onBuild }: ChartBuilderProps) {
  const [config, setConfig] = useState<BuildConfig>(DEFAULT_CONFIG);
  // `configRef` always holds the latest config so `onBuild` is invoked with
  // the current values (React state updates are not synchronous within an
  // event, so closing over `config` would publish a stale config).
  const configRef = useRef<BuildConfig>(config);

  const publish = useCallback(
    (next: BuildConfig) => {
      configRef.current = next;
      setConfig(next);
      onBuild(next);
    },
    [onBuild],
  );

  const setMetric = useCallback(
    (next: string) =>
      publish({ ...configRef.current, metric: next }),
    [publish],
  );
  const setPeriods = useCallback(
    (next: number) =>
      publish({ ...configRef.current, periods: next }),
    [publish],
  );
  const toggleCompare = useCallback(
    (index: number) => {
      const current = configRef.current.comparePeriods;
      const next = current.includes(index)
        ? current.filter((i) => i !== index)
        : [...current, index].sort((a, b) => a - b);
      publish({ ...configRef.current, comparePeriods: next });
    },
    [publish],
  );
  const setBreakdownKey = useCallback(
    (next: string | null) =>
      publish({ ...configRef.current, breakdownKey: next }),
    [publish],
  );
  const setBreakdownPeriod = useCallback(
    (next: number | null) =>
      publish({ ...configRef.current, breakdownPeriodIndex: next }),
    [publish],
  );
  const setKind = useCallback(
    (next: ChartKind) =>
      publish({ ...configRef.current, chart_type: next }),
    [publish],
  );

  const emit = useCallback(() => {
    publish(configRef.current);
  }, [publish]);

  return (
    <form
      onChange={emit}
      className="space-y-4"
      onSubmit={(e) => e.preventDefault()}
    >
      <h2 className="text-base font-semibold">{messages.charts.buildTitle}</h2>

      {/* Chart type — native radios inside a labelled radiogroup (prototype .types). */}
      <div className="field">
        <span className="font-medium" id="chart-type-label">
          {messages.charts.chartType}
        </span>
        <div
          className="types"
          role="radiogroup"
          aria-labelledby="chart-type-label"
        >
          {CHART_KINDS.map(({ kind, label }) => (
            <React.Fragment key={kind}>
              <input
                type="radio"
                name="chart-type"
                id={`ct-${kind}`}
                value={kind}
                checked={config.chart_type === kind}
                onChange={() => setKind(kind)}
              />
              <label htmlFor={`ct-${kind}`}>{label}</label>
            </React.Fragment>
          ))}
        </div>
      </div>

      {/* Metric (trend + comparison). */}
      <div className={cnField('field', config.chart_type !== 'breakdown_bar')}>
        <label htmlFor="charts-metric">{messages.charts.metric}</label>
        <select
          className="input"
          id="charts-metric"
          value={config.metric}
          onChange={(e) => setMetric(e.target.value)}
        >
          {Object.values(SAMPLE_METRICS).map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
            </option>
          ))}
        </select>
      </div>

      {/* Time range (trend only). */}
      <div className={cnField('field', config.chart_type === 'trend_line')}>
        <label htmlFor="charts-time-range">{messages.charts.timeRange}</label>
        <select
          className="input"
          id="charts-time-range"
          value={String(config.periods)}
          onChange={(e) => setPeriods(Number(e.target.value))}
        >
          <option value="4">{messages.charts.last4Quarters}</option>
          <option value="6">{messages.charts.last6Quarters}</option>
          <option value="8">{messages.charts.last8Quarters}</option>
        </select>
      </div>

      {/* Periods to compare (comparison only). */}
      <div className={cnField('field', config.chart_type === 'comparison_bar')}>
        <span className="font-medium">{messages.charts.periodsToCompare}</span>
        <p className="text-xs text-muted">
          {messages.charts.choosePeriodsHint}
        </p>
        <div className="checks">
          {COMPARE_PERIODS.map((label, index) => (
            <label key={label} className="check-item">
              <input
                type="checkbox"
                checked={config.comparePeriods.includes(index)}
                onChange={() => toggleCompare(index)}
              />
              {label}
            </label>
          ))}
        </div>
        {config.comparePeriods.length < 2 && (
            <p className="text-xs text-negative">
              {messages.charts.chooseAtLeast2}
            </p>
          )}
      </div>

      {/* Breakdown of (breakdown only). */}
      <div className={cnField('field', config.chart_type === 'breakdown_bar')}>
        <label htmlFor="charts-breakdown">{messages.charts.breakdownOf}</label>
        <select
          className="input"
          id="charts-breakdown"
          value={config.breakdownKey ?? ''}
          onChange={(e) => setBreakdownKey(e.target.value || null)}
        >
          <option value="cogs">Cost of goods sold</option>
          <option value="opex">Operating expenses</option>
        </select>
      </div>

      {/* Period (breakdown only). */}
      <div className={cnField('field', config.chart_type === 'breakdown_bar')}>
        <label htmlFor="charts-breakdown-period">{messages.charts.period}</label>
        <select
          className="input"
          id="charts-breakdown-period"
          value={
            config.breakdownPeriodIndex == null
              ? ''
              : String(config.breakdownPeriodIndex)
          }
          onChange={(e) =>
            setBreakdownPeriod(e.target.value ? Number(e.target.value) : null)
          }
        >
          <option value="1">{messages.charts.q32026}</option>
          <option value="0">{messages.charts.q22026}</option>
        </select>
      </div>
    </form>
  );
}

function cnField(base: string, show: boolean): string {
  return show ? base : `${base} hidden`;
}
