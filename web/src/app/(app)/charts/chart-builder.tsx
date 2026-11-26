'use client';

import { useState } from 'react';

import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

import { Button } from '@/components/ui/button';
import { Select } from '@/components/ui/select';

type ChartType = 'trend' | 'comparison' | 'breakdown';

const CHART_TYPE_LABELS: Record<ChartType, string> = {
  trend: messages.charts.trend,
  comparison: messages.charts.comparison,
  breakdown: messages.charts.breakdown,
};

const CHART_TYPE_ORDER: ChartType[] = ['trend', 'comparison', 'breakdown'];

interface ChartBuilderProps {
  onBuild: (chartId: string) => void;
}

export function ChartBuilder({ onBuild }: ChartBuilderProps) {
  const [chartType, setChartType] = useState<ChartType>('trend');
  const [metric, setMetric] = useState('');
  const [timeRange, setTimeRange] = useState('4q');
  const [periods, setPeriods] = useState<string[]>([]);

  const availableMetrics = [
    { id: 'revenue', label: 'Revenue' },
    { id: 'expenses', label: 'Expenses' },
    { id: 'profit', label: 'Profit' },
    { id: 'operating_cash_flow', label: 'Operating Cash Flow' },
  ];

  const availablePeriods = [
    { id: 'q3-2026', label: 'Q3 2026' },
    { id: 'q2-2026', label: 'Q2 2026' },
    { id: 'q1-2026', label: 'Q1 2026' },
    { id: 'q4-2025', label: 'Q4 2025' },
  ];

  const handleBuild = () => {
    if (!metric) return;
    const chartId = `chart-${Date.now()}`;
    onBuild(chartId);
  };

  return (
    <div className="space-y-6 p-4">
      <h2 className="text-base font-semibold">{messages.charts.buildTitle}</h2>

      {/* Chart type segmented control */}
      <div className="types">
        {CHART_TYPE_ORDER.map((t) => {
          const active = chartType === t;
          return (
            <label key={t}>
              <input
                type="radio"
                name="chart-type"
                checked={active}
                onChange={() => setChartType(t)}
                className="sr-only"
              />
              {CHART_TYPE_LABELS[t]}
            </label>
          );
        })}
      </div>

      {/* Metric */}
      <div className="field">
        <label>{messages.charts.metric}</label>
        <Select
          value={metric}
          onValueChange={setMetric}
        >
          <option value="">{messages.charts.metric}</option>
          {availableMetrics.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
            </option>
          ))}
        </Select>
      </div>

      {/* Time range */}
      <div className="field">
        <label>{messages.charts.timeRange}</label>
        <div className="seg2">
          <button
            className={cn('bt', timeRange === '4q' && 'active')}
            onClick={() => setTimeRange('4q')}
          >
            4Q
          </button>
          <button
            className={cn('bt', timeRange === '6q' && 'active')}
            onClick={() => setTimeRange('6q')}
          >
            6Q
          </button>
          <button
            className={cn('bt', timeRange === '8q' && 'active')}
            onClick={() => setTimeRange('8q')}
          >
            8Q
          </button>
        </div>
      </div>

      {/* Periods to compare */}
      <div className="field">
        <label>{messages.charts.periodsToCompare}</label>
        <p className="text-xs text-muted">
          {messages.charts.choosePeriodsHint}
        </p>
        <div className="checks">
          {availablePeriods.map((p) => {
            const selected = periods.includes(p.id);
            return (
              <label key={p.id}>
                <input
                  type="checkbox"
                  checked={selected}
                  onChange={(e) => {
                    if (e.target.checked) {
                      setPeriods((prev) => [...prev, p.id]);
                    } else {
                      setPeriods((prev) => prev.filter((id) => id !== p.id));
                    }
                  }}
                />
                {p.label}
              </label>
            );
          })}
        </div>
        {periods.length > 0 && periods.length < 2 && (
          <p className="text-xs text-negative">{messages.charts.chooseAtLeast2}</p>
        )}
      </div>

      <Button variant="primary" onClick={handleBuild} disabled={!metric}>
        Build chart
      </Button>
    </div>
  );
}
