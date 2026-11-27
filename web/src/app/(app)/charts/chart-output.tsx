'use client';

import { useCallback, useMemo } from 'react';

import { messages } from '@/lib/messages';

import {
  BarsChart,
  FigureCard,
  FigTable,
  HBarsChart,
  LineChart,
} from '@/components/chart-figures';
import type { SampleMetricType } from '@/lib/charts-sample';
import {
  chartExportFilename,
  downloadBlob,
  renderChartPdf,
  renderChartPng,
} from '@/lib/chart-export';

export interface ChartOutputProps {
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
  canExport: boolean;
  /** Opaque export metadata (sole source for filename + export content). */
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
  /** Guarded state (e.g. fewer than two comparison periods): renders a
     figure card with only the message, no chart/table/export. */
  guard?: { reason: string; hint: string };
}

/** Prototype-friendly spoken label prefix per series type. */
function chartKindLabel(seriesType: 'trend_line' | 'comparison_bar' | 'breakdown_bar'): string {
  if (seriesType === 'trend_line') return 'Line';
  return 'Bar';
}

export function ChartOutput({
  title,
  sub,
  caption,
  summary,
  labels,
  values,
  formatType,
  seriesType,
  tableHead,
  tableRows,
  canExport,
  exportMeta,
  guard,
}: ChartOutputProps) {
  const chart = useMemo(() => {
    const ariaLabel = `${chartKindLabel(seriesType)} chart. ${summary}`;
    if (seriesType === 'breakdown_bar') {
      const items = tableRows.map((row) => ({
        label: String(row[0] ?? ''),
        value: Number(String(row[1] ?? '').replace(/,/g, '')) || 0,
        text: String(row[2] ?? ''),
      }));
      return <HBarsChart items={items} ariaLabel={ariaLabel} />;
    }
    if (seriesType === 'comparison_bar') {
      return (
        <BarsChart
          labels={labels}
          values={values}
          type={formatType}
          ariaLabel={ariaLabel}
          highlightIndex={values.length - 1}
        />
      );
    }
    return (
      <LineChart
        labels={labels}
        values={values}
        type={formatType}
        ariaLabel={ariaLabel}
      />
    );
  }, [labels, values, formatType, seriesType, tableRows, summary]);

  const right = useMemo(
    () => [...Array(tableRows[0]?.length ?? 0).keys()].filter((i) => i > 0),
    [tableRows],
  );
  const table = <FigTable head={tableHead} rows={tableRows} right={right} />;

  const buildSheet = useCallback(() => ({
    title,
    subtitle: sub,
    summary,
    meta: {
      chartId: exportMeta.chartId,
      companySlug: exportMeta.companySlug,
      companyName: exportMeta.companyName,
      generatedAt: exportMeta.generatedAt,
      periodRange: exportMeta.periodRange,
      currency: exportMeta.currency,
      units: exportMeta.units,
      sources: exportMeta.sources,
    },
    tableHead,
    rows: tableRows,
  }), [
    title, sub, summary, exportMeta, tableHead, tableRows,
  ]);

  const exportPng = useCallback(async () => {
    const sheet = buildSheet();
    const blob = await renderChartPng(sheet, null);
    downloadBlob(blob, chartExportFilename(exportMeta, 'png'));
  }, [buildSheet, exportMeta]);

  const exportPdf = useCallback(async () => {
    const sheet = buildSheet();
    const blob = await renderChartPdf(sheet, null);
    downloadBlob(blob, chartExportFilename(exportMeta, 'pdf'));
  }, [buildSheet, exportMeta]);

  const actions = canExport ? (
    <div className="flex gap-2">
      <button type="button" onClick={() => void exportPng()} className="btn sm">
        {messages.charts.image}
      </button>
      <button type="button" onClick={() => void exportPdf()} className="btn sm">
        {messages.charts.pdf}
      </button>
    </div>
  ) : null;

  if (guard) {
    return (
      <figure className="fcard">
        <b>{guard.reason}</b>
        <span className="sumt">{guard.hint}</span>
      </figure>
    );
  }

  return (
    <>
      <FigureCard
        title={title}
        sub={sub}
        chart={chart}
        table={table}
        caption={caption}
        actions={actions}
      />
      <p className="sumt">{summary}</p>
    </>
  );
}
