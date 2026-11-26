'use client';

import { useCallback, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { devMockChart } from '@/lib/dev-mock-dashboard';

import { ChartBuilder } from './chart-builder';
import { ChartOutput } from './chart-output';

interface ChartOutputData {
  chart_id: string;
  labels: string[];
  datasets: Array<{
    label: string;
    units: string;
    currency: string;
    series_type: 'kpi' | 'forecast' | 'anomaly';
    data: (string | null)[];
  }>;
  variance_rows: Array<{
    name: string;
    actual: string | null;
    budget: string | null;
    variance: string | null;
    favourable: boolean;
  }>;
  export: {
    company_name: string;
    company_slug: string;
    currency: string;
    generated_at: string;
    period_range: string;
    units: string;
  };
  reason: string | null;
}

export interface ChartsScreenProps {
  user: CurrentUser;
  permissions: readonly string[];
}

export function ChartsScreen({ user, permissions }: ChartsScreenProps) {
  void user;
  void permissions;
  const [output, setOutput] = useState<ChartOutputData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');

  const loadChart = useCallback(async (chartId: string) => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE_PATH}/charts/${chartId}`, {
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) throw new Error('failed');
      const body = (await response.json()) as ChartOutputData;
      setOutput(body);
    } catch {
      const seeded = devMockChart();
      if (seeded) {
        setOutput({ ...seeded, chart_id: chartId });
      } else {
        setError(messages.charts.subtitle);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  return (
    <div className="lay">
      <aside className="panel">
        <ChartBuilder onBuild={loadChart} />
      </aside>
      <main className="out">
        {output && (
          <ChartOutput
            data={output}
            viewMode={viewMode}
            onViewModeChange={setViewMode}
          />
        )}
        {!output && !loading && !error && (
          <div className="empty">
            <p className="text-muted">{messages.charts.buildTitle}</p>
          </div>
        )}
        {error && (
          <div className="empty">
            <p className="text-negative">{error}</p>
          </div>
        )}
      </main>
    </div>
  );
}
