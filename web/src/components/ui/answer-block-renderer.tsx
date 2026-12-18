'use client';

import { useState } from 'react';

import type { AnswerTableBlock, ChartPayload } from '@/lib/api/events';

export interface AnswerBlockRendererProps {
  tableBlocks: AnswerTableBlock[];
  chartBlocks: ChartPayload[];
  onCitation?: (citation: Record<string, unknown>) => void;
}

function TableBlockView({ block }: { block: AnswerTableBlock }) {
  const highlighted = block.highlighted_row ?? -1;
  const unitLabel = [block.currency, block.units].filter(Boolean).join(' ');
  return (
    <section className="answer-block answer-table" aria-label={block.title}>
      <header className="answer-block-header">
        <h3>{block.title}</h3>
        <span className="badge badge-calculated">calculated</span>
      </header>
      {unitLabel ? <p className="answer-block-meta">{unitLabel}</p> : null}
      {block.period ? <p className="answer-block-meta">{block.period}</p> : null}
      <div className="answer-table-scroll">
        <table>
          <thead>
            <tr>
              {(block.headers ?? []).map((header, index) => (
                <th key={`${header}-${index}`} scope="col">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(block.rows ?? []).map((row, rowIndex) => (
              <tr key={rowIndex} data-highlighted={rowIndex === highlighted ? 'true' : undefined}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ChartBlockView({ chart }: { chart: ChartPayload }) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  const datasets = chart.series ?? [];
  const labels = datasets[0]?.points?.map((point) => point.period ?? '') ?? [];
  return (
    <section className="answer-block answer-chart" aria-label={chart.chart_id}>
      <header className="answer-block-header">
        <h3>{chart.chart_id.replace(/_/g, ' ')}</h3>
        <div className="answer-chart-toggle" role="group" aria-label="Chart or table view">
          <button
            type="button"
            aria-pressed={view === 'chart'}
            onClick={() => setView('chart')}
          >
            Chart
          </button>
          <button
            type="button"
            aria-pressed={view === 'table'}
            onClick={() => setView('table')}
          >
            Table
          </button>
        </div>
      </header>
      {view === 'chart' ? (
        <div className="answer-chart-series" role="img" aria-label={`${chart.chart_id} series`}>
          {datasets.map((dataset, index) => (
            <div key={dataset.label ?? index} className="answer-chart-series-row">
              <span>{dataset.label ?? chart.chart_id}</span>
              <span>
                {(dataset.data ?? []).map((value, pointIndex) => (
                  <span key={pointIndex} className="answer-chart-point" title={labels[pointIndex]}>
                    {value ?? '—'}
                  </span>
                ))}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <div className="answer-table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Period</th>
                {datasets.map((dataset, index) => (
                  <th key={dataset.label ?? index} scope="col">
                    {dataset.label ?? chart.chart_id}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {labels.map((label, rowIndex) => (
                <tr key={rowIndex}>
                  <td>{label}</td>
                  {datasets.map((dataset, index) => (
                    <td key={dataset.label ?? index}>{dataset.data?.[rowIndex] ?? '—'}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function AnswerBlockRenderer({
  tableBlocks,
  chartBlocks,
}: AnswerBlockRendererProps) {
  if (tableBlocks.length === 0 && chartBlocks.length === 0) return null;
  return (
    <div className="answer-blocks" data-testid="answer-blocks">
      {tableBlocks.map((block, index) => (
        <TableBlockView key={`${block.source_table_id ?? block.title}-${index}`} block={block} />
      ))}
      {chartBlocks.map((chart, index) => (
        <ChartBlockView key={`${chart.chart_id}-${index}`} chart={chart} />
      ))}
    </div>
  );
}
