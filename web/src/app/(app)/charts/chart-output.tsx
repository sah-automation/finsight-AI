'use client';

import {
  BarChart,
  Bar,
  LineChart,
  Line,
  ResponsiveContainer,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';

import { messages } from '@/lib/messages';

interface ChartOutputProps {
  data: {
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
      source_document_list: string[];
      units: string;
    };
    reason: string | null;
  };
  viewMode: 'chart' | 'table';
  onViewModeChange: (mode: 'chart' | 'table') => void;
}

type ExportFormat = 'png' | 'pdf';

/**
 * Chart output panel matching prototype `.out` / `.fcard`.
 *
 * Uses Recharts v3 with `accessibilityLayer={true}`. Renders LineChart for
 * trend/comparison, BarChart for breakdown. Falls back to a table that
 * matches chart data exactly. Export (Image/PDF) only where drawn.
 */
export function ChartOutput({
  data,
  viewMode,
  onViewModeChange,
}: ChartOutputProps) {
  const { chart_id, labels, datasets, export: exportMeta } = data;

  const firstDs = datasets[0];
  const chartData = labels.map((label, i) => {
    const row: Record<string, unknown> = { name: label };
    for (const ds of datasets) {
      row[ds.label] = ds.data[i] !== null ? Number(ds.data[i]) : null;
    }
    return row;
  });

  const handleExport = (format: ExportFormat) => {
    const date = new Date().toISOString().slice(0, 10);
    const filename = `chart-${chart_id}-${exportMeta.company_slug}-${date}.${format}`;
    console.log(`Exporting ${format.toUpperCase()}: ${filename}`);
  };

  if (viewMode === 'table') {
    return (
      <div className="fcard">
        <div className="fh">
          <div>
            <b>{firstDs?.label ?? chart_id}</b>
            <span>{firstDs?.units ?? ''}</span>
          </div>
          <div className="fa">
            <button
              className="bt"
              onClick={() => onViewModeChange('chart')}
            >
              {messages.charts.chart}
            </button>
            <button
              className="bt active"
              onClick={() => onViewModeChange('table')}
            >
              {messages.charts.table}
            </button>
          </div>
        </div>
        <div className="fig">
          <table>
            <thead>
              <tr>
                <th>{messages.dashboard.columns.item}</th>
                {datasets.map((ds) => (
                  <th key={ds.label} className="r">
                    {ds.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {chartData.map((row, i) => (
                <tr key={i}>
                  <td>{String(row.name)}</td>
                  {datasets.map((ds) => (
                    <td key={ds.label} className="r num">
                      {row[ds.label] !== null ? `${row[ds.label]}` : '—'}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <figcaption>
            {messages.charts.source}:{' '}
            {exportMeta.source_document_list.join(', ')}
          </figcaption>
        </div>
        <div className="df">
          <button
            className="bt"
            onClick={() => handleExport('png')}
          >
            {messages.charts.image}
          </button>
          <button
            className="bt"
            onClick={() => handleExport('pdf')}
          >
            {messages.charts.pdf}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="fcard">
      <div className="fh">
        <div>
          <b>{firstDs?.label ?? chart_id}</b>
          <span>{firstDs?.units ?? ''}</span>
        </div>
        <div className="fa">
          <button
            className="bt active"
            onClick={() => onViewModeChange('chart')}
          >
            {messages.charts.chart}
          </button>
          <button
            className="bt"
            onClick={() => onViewModeChange('table')}
          >
            {messages.charts.table}
          </button>
        </div>
      </div>
      <div className="fig">
        <ResponsiveContainer width="100%" height={320}>
          {firstDs?.series_type === 'anomaly' ? (
            <BarChart data={chartData} accessibilityLayer={true}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Bar dataKey={firstDs.label} fill="var(--accent)" />
            </BarChart>
          ) : (
            <LineChart data={chartData} accessibilityLayer={true}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Legend />
              {datasets.map((ds) => (
                <Line
                  key={ds.label}
                  dataKey={ds.label}
                  name={ds.label}
                  stroke="var(--accent)"
                  dot={false}
                />
              ))}
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>
      <div className="df">
        {datasets.map((ds) => {
          const last = ds.data[ds.data.length - 1];
          return (
            <span key={ds.label} className="num">
              {ds.label}: {last !== null ? `${last}` : '—'}
            </span>
          );
        })}
        <button
          className="bt"
          onClick={() => handleExport('png')}
        >
          {messages.charts.image}
        </button>
        <button
          className="bt"
          onClick={() => handleExport('pdf')}
        >
          {messages.charts.pdf}
        </button>
      </div>
      <figcaption>
        {messages.charts.source}:{' '}
        {exportMeta.source_document_list.join(', ')}
      </figcaption>
      {data.reason && (
        <p className="text-xs text-muted mt-2">{data.reason}</p>
      )}
    </div>
  );
}
