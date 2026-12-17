'use client';

import type { ReactNode } from 'react';

import {
  messages,
} from '@/lib/messages';
import type {
  SourceViewerHighlight,
  SourceViewerResponse,
  SourceViewerTable,
} from '@/lib/api/events';

export function formatSourceTable(table: SourceViewerTable): ReactNode {
  const headers = table.headers ?? [];
  const rows = table.rows ?? [];

  if (!headers.length && !rows.length) {
    return <pre className="text-xs text-secondary whitespace-pre-wrap">{table.text ?? ''}</pre>;
  }

  return (
    <div className="fig">
      <table className="min-w-full border-collapse text-sm">
        {headers.length > 0 && (
          <thead>
            <tr>
              {headers.map((header, i) => (
                <th key={i} className="h-[40px] px-3 text-left text-[12px] font-medium bg-subtle border-b border-line whitespace-nowrap">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {Array.isArray(row)
                ? row.map((cell, cellIndex) => (
                    <td key={cellIndex} className="h-[40px] px-3 text-left border-b border-line whitespace-nowrap text-primary">
                      {String(cell)}
                    </td>
                  ))
                : Object.entries(row).map(([key, value]) => (
                    <td key={key} className="h-[40px] px-3 text-left border-b border-line whitespace-nowrap text-primary">
                      {String(value)}
                    </td>
                  ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function highlightSourceText(text: string, highlight: SourceViewerHighlight | null | undefined): ReactNode {
  if (!highlight || !text) {
    return <span className="whitespace-pre-wrap">{text}</span>;
  }

  const start = highlight.start_char ?? highlight.char_start ?? highlight.start ?? highlight.s ?? 0;
  const end = highlight.end_char ?? highlight.char_end ?? highlight.end ?? highlight.e ?? 0;
  const safeStart = Math.max(0, Math.min(start, text.length));
  const safeEnd = Math.max(safeStart, Math.min(end, text.length));

  const before = text.slice(0, safeStart);
  const highlighted = text.slice(safeStart, safeEnd);
  const after = text.slice(safeEnd);

  return (
    <span className="whitespace-pre-wrap">
      {before}
      <mark tabIndex={0} className="bg-highlight px-1 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 focus-visible:ring-offset-surface">{highlighted}</mark>
      {after}
    </span>
  );
}

export function sourceHighlightStart(highlight: SourceViewerHighlight | null | undefined): number | null {
  if (!highlight) return null;
  return highlight.start_char ?? highlight.char_start ?? highlight.start ?? highlight.s ?? null;
}

function getTableContext(table: SourceViewerTable): string | undefined {
  return (table.context ?? table.ctx ?? table.context_text) as string | undefined;
}

function getTableCaption(table: SourceViewerTable): string | undefined {
  return (table.caption ?? table.unit ?? table.u ?? table.caption_text) as string | undefined;
}

function getTableTitle(table: SourceViewerTable, index: number): string {
  const tableId = table.table_id ?? table.id;
  return tableId ? `Table ${tableId}` : `Table ${index + 1}`;
}

export function SourceViewerContent({ data }: { data: SourceViewerResponse }) {
  const contentType = data.content_type ?? 'text';

  // For table content type, render tables with prototype structure
  if (contentType === 'table' && (data.table || (data.tables && data.tables.length > 0))) {
    const tables = data.tables && data.tables.length > 0 ? data.tables : [data.table!].filter(Boolean);

    return (
      <div className="space-y-4">
        {tables.map((table, index) => (
          <div key={table.table_id ?? table.id ?? index} className="space-y-2">
            {/* Context text before table (prototype .ctx) */}
            {getTableContext(table) && (
              <p className="ctx text-[13px] leading-[20px] text-secondary mb-3">
                {getTableContext(table)}
              </p>
            )}
            {/* Table title (prototype h3) */}
            <h3 className="text-[14px] leading-[20px] font-semibold text-primary">
              {getTableTitle(table, index)}
            </h3>
            {/* Caption/unit text (prototype .u) */}
            {getTableCaption(table) && (
              <p className="u text-[12px] leading-[16px] text-muted mb-3">
                {getTableCaption(table)}
              </p>
            )}
            {/* Table wrapped in .fig (prototype) */}
            {formatSourceTable(table)}
          </div>
        ))}
      </div>
    );
  }

  // For text content type, render text with optional tables in details
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div className="flex items-center gap-2 text-xs font-medium text-secondary">
          <span className="rounded-full bg-accent-subtle px-2 py-0.5 text-accent">
            {messages.sourceViewer.textContent}
          </span>
        </div>
        <div className="prose prose-sm max-w-none text-primary whitespace-pre-wrap leading-relaxed text-sm leading-relaxed">
          {highlightSourceText(data.text ?? '', data.highlight ?? null)}
        </div>
      </div>

      {data.tables?.length && data.tables.length > 0 && (
        <details className="group border-t border-line pt-4">
          <summary className="flex items-center gap-2 cursor-pointer text-sm font-medium text-primary">
            <span className="rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary">
              {messages.sourceViewer.tableContent}
            </span>
            <svg className="w-4 h-4 text-secondary group-open:rotate-180 transition-transform" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" d="M19 9l-7 7-7-7" />
            </svg>
          </summary>
          <div className="mt-3 space-y-4">
            {data.tables.map((table, index) => (
              <div key={table.table_id ?? table.id ?? index} className="space-y-2">
                {/* Context text before table (prototype .ctx) */}
                {getTableContext(table) && (
                  <p className="ctx text-[13px] leading-[20px] text-secondary mb-3">
                    {getTableContext(table)}
                  </p>
                )}
                {/* Table title (prototype h3) */}
                <h3 className="text-[14px] leading-[20px] font-semibold text-primary">
                  {getTableTitle(table, index)}
                </h3>
                {/* Caption/unit text (prototype .u) */}
                {getTableCaption(table) && (
                  <p className="u text-[12px] leading-[16px] text-muted mb-3">
                    {getTableCaption(table)}
                  </p>
                )}
                {/* Table wrapped in .fig (prototype) */}
                {formatSourceTable(table)}
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
