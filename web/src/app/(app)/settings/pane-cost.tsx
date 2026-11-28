'use client';

import * as React from 'react';
import { useCallback, useEffect, useState } from 'react';

import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { devMockCost } from '@/lib/dev-mock-dashboard';

interface CostSummary {
  total_usd: string;
  budget_usd: string | null;
  budget_used_pct: number | null;
  currency: string;
  month: string;
}

interface CostService {
  service: string;
  usage: string;
  cost_usd: string;
}

interface CostModel {
  model: string;
  used_for: string;
  calls: string;
  tokens_in_out: string;
  cost_usd: string;
}

interface CostDaily {
  day: string;
  usd: string;
}

export interface PaneCostProps {
  permissions: readonly string[];
}

const MONTHS = [
  { value: '0', label: messages.settings.cost.monthNov2026 },
  { value: '1', label: messages.settings.cost.monthOct2026 },
];

export function PaneCost({ permissions }: PaneCostProps) {
  void permissions;
  const [month, setMonth] = useState('0');
  const [summary, setSummary] = useState<CostSummary | null>(null);
  const [services, setServices] = useState<CostService[]>([]);
  const [models, setModels] = useState<CostModel[]>([]);
  const [daily, setDaily] = useState<CostDaily[]>([]);
  const [budget, setBudget] = useState<{ monthly_budget_usd: string | null; current_spend_usd: string; percent_used: number | null } | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [sumResp, svcResp, modResp, dailyResp, budResp] = await Promise.all([
        fetch(`${API_BASE_PATH}/cost/summary?month=${month}`, {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        }),
        fetch(`${API_BASE_PATH}/cost/by-service?month=${month}`, {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        }),
        fetch(`${API_BASE_PATH}/cost/by-model?month=${month}`, {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        }),
        fetch(`${API_BASE_PATH}/cost/daily?month=${month}`, {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        }),
        fetch(`${API_BASE_PATH}/cost/budget?month=${month}`, {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        }),
      ]);
      const [sumBody] = await Promise.all([sumResp.json()]);
      setSummary(sumBody as CostSummary);
      if (svcResp.ok) {
        const svcBody = (await svcResp.json()) as { items: CostService[] };
        setServices(svcBody.items);
      }
      if (modResp.ok) {
        const modBody = (await modResp.json()) as { items: CostModel[] };
        setModels(modBody.items);
      }
      if (dailyResp.ok) {
        const dailyBody = (await dailyResp.json()) as { items: CostDaily[] };
        setDaily(dailyBody.items);
      }
      if (budResp.ok) {
        const budBody = (await budResp.json()) as {
          monthly_budget_usd: string | null;
          current_spend_usd: string;
          percent_used: number | null;
        };
        setBudget(budBody);
      }
    } catch {
      const seeded = devMockCost();
      if (seeded) {
        setSummary(seeded.summary);
        setServices(seeded.services);
        setModels(seeded.models);
        setDaily(seeded.daily);
        setBudget(seeded.budget);
      }
    } finally {
      setLoading(false);
    }
  }, [month]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [month, load]);

  const total = summary ? Number(summary.total_usd) : 0;
  const budgetUsd = budget?.monthly_budget_usd ? Number(budget.monthly_budget_usd) : null;
  const pct = budget?.percent_used ?? (budgetUsd !== null && budgetUsd > 0 ? Math.round((total / budgetUsd) * 100) : 0);

  if (loading) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{messages.settings.cost.title}</p>
        <div className="h-24 rounded-md bg-subtle" />
      </div>
    );
  }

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
          className="input w-auto"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        >
          {MONTHS.map((m) => (
            <option key={m.value} value={m.value}>
              {m.label}
            </option>
          ))}
        </select>
      </div>

      <div className="seats" id="ck">
        {[
          {
            label: 'Total spend',
            value: summary ? `$${Number(summary.total_usd).toFixed(2)}` : '$0.00',
          },
          {
            label: 'Budget',
            value: budgetUsd !== null ? `$${budgetUsd.toFixed(2)}` : '—',
          },
          {
            label: 'Budget used',
            value: `${pct}%`,
          },
          {
            label: 'Currency',
            value: summary ? summary.currency : 'USD',
          },
        ].map((t) => (
          <div key={t.label} className="seat">
            {t.label}
            <b className="num">{t.value}</b>
          </div>
        ))}
      </div>

      <div className="card" style={{ padding: 'var(--s4)' }}>
        <div className="flex justify-between gap-3 flex-wrap">
          <b>
            {messages.settings.cost.monthlyBudget}
          </b>
          <span className="num">
            {budgetUsd !== null
              ? messages.settings.cost.usedOfBudget(
                  `USD ${total.toFixed(2)}`,
                  `${budgetUsd.toFixed(2)}`,
                )
              : `USD ${total.toFixed(2)} (no budget set)`}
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
              width: `${Math.min(pct, 100)}%`,
            }}
          />
        </div>
        <p className="hint">
          {messages.settings.cost.percentUsed(String(pct))}
        </p>
      </div>

      <div className="fcard" id="cdaily">
        <div className="fh">
          <div>
            <b>{messages.settings.cost.spendPerDay}</b>
            <span>{messages.settings.cost.spendPerDaySub}</span>
          </div>
        </div>
        <div className="cv">
          <DailySpendChart data={daily} />
        </div>
        <figcaption>{messages.settings.cost.costsAreEstimates}</figcaption>
      </div>

      <h3 className="text-base font-semibold">
        {messages.settings.cost.byService}
      </h3>
      <div className="tw">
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
            {services.map((s) => {
              const share = total > 0 ? ((Number(s.cost_usd) / total) * 100).toFixed(1) : '0.0';
              return (
                <tr key={s.service}>
                  <td>{s.service}</td>
                  <td>{s.usage}</td>
                  <td className="num">
                    ${s.cost_usd}
                  </td>
                  <td className="num">
                    {share}%
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <h3 className="text-base font-semibold">
        {messages.settings.cost.modelCalls}
      </h3>
      <div className="tw">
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
            {models.map((m) => (
              <tr key={m.model}>
                <td>{m.model}</td>
                <td>{m.used_for}</td>
                <td className="num">
                  {m.calls}
                </td>
                <td className="num">
                  {m.tokens_in_out}
                </td>
                <td className="num">
                  ${m.cost_usd}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="hint" id="crc">
        {messages.settings.cost.reconcile()}
      </p>
    </>
  );
}

function DailySpendChart({ data }: { data: CostDaily[] }) {
  if (data.length === 0) return <div className="h-24 rounded-md bg-subtle" />;

  const width = 640;
  const height = 220;
  const L = 52;
  const R = 24;
  const T = 28;
  const B = 32;

  const values = data.map((d) => Number(d.usd || 0));
  const hi = Math.max(...values) * 1.15;
  const y = (a: number) => T + (hi - a) * ((height - T - B) / hi);
  const bw = Math.min(64, ((width - L - R) / values.length) * 0.55);

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      role="img"
      font-family="var(--font)"
      className="w-full h-auto"
    >
      {values.map((_, i) => {
        const t = hi * (i / 3);
        return (
          <React.Fragment key={`grid-${i}`}>
            <line
              x1={L}
              x2={width - R}
              y1={y(t)}
              y2={y(t)}
              stroke="var(--border-subtle)"
            />
            <text
              x={L - 8}
              y={y(t) + 4}
              textAnchor="end"
              fill="var(--text-muted)"
              fontSize="11"
            >
              {t.toFixed(0)}
            </text>
          </React.Fragment>
        );
      })}
      {values.map((a, i) => {
        const cx = L + (i + 0.5) * ((width - L - R) / values.length);
        const hl = values.length - 1 === i;
        return (
          <React.Fragment key={`bar-${i}`}>
            <rect
              x={cx - bw / 2}
              y={y(a)}
              width={bw}
              height={y(0) - y(a)}
              rx={3}
              fill={hl ? 'var(--accent)' : 'var(--accent-subtle)'}
              fillOpacity={hl ? 1 : 0.35}
            />
            <text
              x={cx}
              y={y(a) - 8}
              textAnchor="middle"
              fontSize="12"
              fontWeight="600"
              fill="var(--text-primary)"
            >
              {a.toFixed(2)}
            </text>
            <text
              x={cx}
              y={height - 10}
              textAnchor="middle"
              fontSize="11"
              fill="var(--text-muted)"
            >
              {String(i + 1)}
            </text>
          </React.Fragment>
        );
      })}
    </svg>
  );
}
