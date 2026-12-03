'use client';

import * as React from 'react';
import { useCallback, useEffect, useState } from 'react';

import type { components } from '@/generated/api';
import { api } from '@/lib/api/client';
import { reconciliationCopy } from '@/lib/cost/reconciliation-copy';
import { messages } from '@/lib/messages';

type CostSummary = components['schemas']['MonthlyCostSummaryResponse'];
type ServiceRow = components['schemas']['ServiceCostRowResponse'];
type ModelRow = components['schemas']['ModelCostRowResponse'];
type DailyPoint = components['schemas']['DailyCostPointResponse'];
type BudgetStatus = components['schemas']['BudgetStatusResponse'];

interface CostData {
  summary: CostSummary;
  services: ServiceRow[];
  models: ModelRow[];
  daily: DailyPoint[];
  budget: BudgetStatus;
}

export interface PaneCostProps {
  permissions: readonly string[];
}

const COUNT_FORMAT = new Intl.NumberFormat('en-US');

function monthValue(date: Date): string {
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`;
}

function buildMonthOptions(): { value: string; label: string }[] {
  const now = new Date();
  const current = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1));
  const previous = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  const currentValue = monthValue(current);
  const previousValue = monthValue(previous);
  return [
    {
      value: currentValue,
      label: messages.settings.cost.monthOption(currentValue, true),
    },
    {
      value: previousValue,
      label: messages.settings.cost.monthOption(previousValue, false),
    },
  ];
}

const MONTHS = buildMonthOptions();

function formatCount(value: number): string {
  return COUNT_FORMAT.format(value);
}

async function fetchCostData(month: string): Promise<CostData> {
  const [summary, services, models, daily, budget] = await Promise.all([
    api.GET('/cost/summary', { params: { query: { month } } }),
    api.GET('/cost/by-service', { params: { query: { month } } }),
    api.GET('/cost/by-model', { params: { query: { month } } }),
    api.GET('/cost/daily', { params: { query: { month } } }),
    api.GET('/cost/budget', { params: { query: { month } } }),
  ]);

  if (
    !summary.data ||
    !services.data ||
    !models.data ||
    !daily.data ||
    !budget.data
  ) {
    throw new Error('cost data unavailable');
  }

  return {
    summary: summary.data,
    services: services.data.items,
    models: models.data.items,
    daily: daily.data.items,
    budget: budget.data,
  };
}

export function PaneCost({ permissions }: PaneCostProps) {
  void permissions;
  const [month, setMonth] = useState(MONTHS[0]!.value);
  const [data, setData] = useState<CostData | null>(null);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const [view, setView] = useState<'chart' | 'table'>('chart');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await fetchCostData(month));
      setFailure(null);
    } catch {
      setData(null);
      setFailure(messages.settings.cost.error);
    } finally {
      setLoading(false);
    }
  }, [month]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{messages.settings.cost.title}</p>
        <div className="h-24 rounded-md bg-subtle" />
      </div>
    );
  }

  const summary = data?.summary ?? null;
  const budget = data?.budget ?? null;
  const services = data?.services ?? [];
  const models = data?.models ?? [];
  const daily = data?.daily ?? [];
  const percentUsed = budget?.percent_used ?? 0;
  const currentSpend = messages.settings.cost.usd(budget?.current_spend_usd ?? '0.00');

  return (
    <>
      <div className="ph">
        <div>
          <h2>{messages.settings.cost.title}</h2>
          <p className="d">{messages.settings.cost.description}</p>
        </div>
        <label className="sr-only" htmlFor="cost-month">
          {messages.settings.cost.month}
        </label>
        <select
          id="cost-month"
          className="input"
          style={{ width: 'auto' }}
          value={month}
          onChange={(event) => setMonth(event.target.value)}
        >
          {MONTHS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </div>

      <div className="seats" id="ck">
        {[
          {
            label: messages.settings.cost.tileTotalSpend,
            value: messages.settings.cost.usd(summary?.total_usd ?? '0.00'),
          },
          {
            label: messages.settings.cost.tileQuestionsAnswered,
            value: formatCount(summary?.questions_answered ?? 0),
          },
          {
            label: messages.settings.cost.tileDocumentsProcessed,
            value: formatCount(summary?.documents_processed ?? 0),
          },
          {
            label: messages.settings.cost.tileCostPerQuestion,
            value: summary?.cost_per_question_usd
              ? messages.settings.cost.usd(summary.cost_per_question_usd)
              : messages.settings.cost.emptyValue,
          },
        ].map((tile) => (
          <div key={tile.label} className="seat">
            {tile.label}
            <b className="num">{tile.value}</b>
          </div>
        ))}
      </div>

      <div className="card" style={{ padding: 'var(--s4)' }}>
        <div className="flex justify-between gap-3 flex-wrap">
          <b>{messages.settings.cost.monthlyBudget}</b>
          <span className="num">
            {budget?.monthly_budget_usd
              ? messages.settings.cost.usedOfBudget(
                  currentSpend,
                  budget.monthly_budget_usd,
                )
              : `${currentSpend} ${messages.settings.cost.noBudgetSet}`}
          </span>
        </div>
        <div
          className="h-2 overflow-hidden"
          style={{
            background: 'var(--bg-subtle)',
            borderRadius: 4,
          }}
        >
          <i
            className="h-full"
            style={{
              background: 'var(--bg-inverse)',
              width: `${Math.min(percentUsed, 100)}%`,
            }}
          />
        </div>
        <p className="hint">{messages.settings.cost.percentUsed(String(percentUsed))}</p>
      </div>

      <div className="fcard" id="cdaily">
        <div className="fh">
          <div>
            <b>{messages.settings.cost.spendPerDay}</b>
            <span>{messages.settings.cost.spendPerDaySub}</span>
          </div>
          <div className="fa">
            <div
              className="seg2"
              role="group"
              aria-label={messages.charts.chartOrTable}
            >
              <button
                data-v="chart"
                aria-pressed={view === 'chart'}
                onClick={() => setView('chart')}
              >
                {messages.charts.chart}
              </button>
              <button
                data-v="table"
                aria-pressed={view === 'table'}
                onClick={() => setView('table')}
              >
                {messages.charts.table}
              </button>
            </div>
          </div>
        </div>
        <div className={`cv${view === 'table' ? ' hidden' : ''}`}>
          <DailySpendChart data={daily} />
        </div>
        <div className={`ct${view === 'table' ? '' : ' hidden'}`}>
          <DailySpendTable data={daily} />
        </div>
        <figcaption>{messages.settings.cost.costsAreEstimates}</figcaption>
      </div>

      <h3 className="text-base font-semibold">{messages.settings.cost.byService}</h3>
      {/* `.cards` + `data-l`/`k-t` mirror prototype cardify(): at 640px each
          table collapses to labelled cards. */}
      <div className="tw cards">
        <table>
          <thead>
            <tr>
              <th scope="col">{messages.settings.cost.tableService}</th>
              <th scope="col">{messages.settings.cost.tableUsage}</th>
              <th scope="col" className="text-right">
                {messages.settings.cost.tableCost}
              </th>
              <th scope="col" className="text-right">
                {messages.settings.cost.tableShare}
              </th>
            </tr>
          </thead>
          <tbody>
            {services.map((service) => (
              <tr key={service.service}>
                <td className="k-t">{service.service}</td>
                <td data-l={messages.settings.cost.tableUsage}>
                  {formatCount(service.usage)}
                </td>
                <td className="num" data-l={messages.settings.cost.tableCost}>
                  ${service.cost_usd}
                </td>
                <td className="num" data-l={messages.settings.cost.tableShare}>
                  {service.share_pct.toFixed(1)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 className="text-base font-semibold">{messages.settings.cost.modelCalls}</h3>
      <div className="tw cards">
        <table>
          <thead>
            <tr>
              <th scope="col">{messages.settings.cost.tableModel}</th>
              <th scope="col">{messages.settings.cost.tableUsedFor}</th>
              <th scope="col" className="text-right">
                {messages.settings.cost.tableCalls}
              </th>
              <th scope="col" className="text-right">
                {messages.settings.cost.tableTokens}
              </th>
              <th scope="col" className="text-right">
                {messages.settings.cost.tableCost}
              </th>
            </tr>
          </thead>
          <tbody>
            {models.map((model) => (
              <tr key={model.model}>
                <td className="k-t">{model.model}</td>
                <td data-l={messages.settings.cost.tableUsedFor}>{model.used_for}</td>
                <td className="num" data-l={messages.settings.cost.tableCalls}>
                  {formatCount(model.calls)}
                </td>
                <td className="num" data-l={messages.settings.cost.tableTokens}>
                  {formatCount(model.tokens_in)} / {formatCount(model.tokens_out)}
                </td>
                <td className="num" data-l={messages.settings.cost.tableCost}>
                  ${model.cost_usd}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="hint" id="crc">
        {failure ??
          reconciliationCopy(budget?.reconciliation, budget?.reconcile_tolerance_percent)}
      </p>
    </>
  );
}

function DailySpendChart({ data }: { data: DailyPoint[] }) {
  if (data.length === 0) return <div className="h-24 rounded-md bg-subtle" />;

  const values = data.map((point) => Number(point.cost_usd || 0));
  // If nothing was spent this month, draw nothing (no degenerate axis,
  // no zero labels, no zero-height bars). Matches user expectation:
  // no data → nothing, data → bars.
  if (values.every((value) => value === 0)) {
    return <div className="h-24 rounded-md bg-subtle" />;
  }

  const width = 640;
  const height = 220;
  const L = 52;
  const R = 24;
  const T = 28;
  const B = 32;

  const hi = Math.max(...values) * 1.15;
  const y = (value: number) => T + (hi - value) * ((height - T - B) / hi);
  const barWidth = Math.min(64, ((width - L - R) / values.length) * 0.55);
  // Matches prototype charts.js `num(v,d)` and `tick()`: axis labels whole
  // numbers (0 decimals), bar values one decimal.
  const num0 = (v: number) =>
    new Intl.NumberFormat('en-US', {
      minimumFractionDigits: 0,
      maximumFractionDigits: 0,
    }).format(v);
  const num1 = (v: number) =>
    new Intl.NumberFormat('en-US', {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    }).format(v);
  // Prototype narrow(): day labels every 5th day on mobile, every 2nd on desktop.
  const narrow =
    typeof window !== 'undefined' && window.innerWidth <= 640;
  const showDayLabel = (day: number) =>
    narrow ? (day - 1) % 5 === 0 : day % 2 === 1;

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      role="img"
      fontFamily="var(--font)"
      className="w-full h-auto"
    >
      {/* Prototype grid(): exactly 4 y-axis gridlines at hi*i/3 for i=0..3. */}
      {[0, 1, 2, 3].map((i) => {
        const tick = hi * (i / 3);
        return (
          <React.Fragment key={`grid-${i}`}>
            <line
              x1={L}
              x2={width - R}
              y1={y(tick)}
              y2={y(tick)}
              stroke="var(--border-subtle)"
            />
            <text
              x={L - 8}
              y={y(tick) + 4}
              textAnchor="end"
              fill="var(--text-muted)"
              fontSize="11"
            >
              {num0(tick)}
            </text>
          </React.Fragment>
        );
      })}
      {values.map((value, index) => {
        const center = L + (index + 0.5) * ((width - L - R) / values.length);
        const day = index + 1;
        const highlighted = values.length - 1 === index;
        return (
          <React.Fragment key={`bar-${index}`}>
            <rect
              x={center - barWidth / 2}
              y={y(value)}
              width={barWidth}
              height={y(0) - y(value)}
              rx={3}
              fill={highlighted ? 'var(--accent)' : 'var(--accent-subtle)'}
              fillOpacity={highlighted ? 1 : 0.35}
            />
            <text
              x={center}
              y={y(value) - 8}
              textAnchor="middle"
              fontSize="12"
              fontWeight="600"
              fill="var(--text-primary)"
            >
              {num1(value)}
            </text>
            {showDayLabel(day) && (
              <text
                x={center}
                y={height - 10}
                textAnchor="middle"
                fontSize="11"
                fill="var(--text-muted)"
              >
                {String(day)}
              </text>
            )}
          </React.Fragment>
        );
      })}
    </svg>
  );
}

function DailySpendTable({ data }: { data: DailyPoint[] }) {
  if (data.length === 0) return <div className="h-24 rounded-md bg-subtle" />;
  return (
    <div className="fig" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">{messages.settings.cost.tableDay}</th>
            <th scope="col" className="text-right">
              {messages.settings.cost.tableUsd}
            </th>
          </tr>
        </thead>
        <tbody>
          {data.map((point, index) => (
            <tr key={point.date}>
              <td>{String(index + 1)}</td>
              <td className="num text-right">
                {Number(point.cost_usd || 0).toFixed(2)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
