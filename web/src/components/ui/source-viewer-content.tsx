'use client';

import type { ReactNode } from 'react';

import { messages } from '@/lib/messages';
import {
  parseSourceText,
  type SourceTextOffsetRange,
} from '@/components/ui/source-text-blocks';
import type {
  SourceViewerHighlight,
  SourceViewerResponse,
  SourceViewerTable,
} from '@/lib/api/events';

type HighlightRowIndex = number | null;

function highlightStart(highlight: SourceViewerHighlight | null | undefined): number | null {
  if (!highlight) return null;
  return highlight.start_char ?? highlight.char_start ?? highlight.start ?? highlight.s ?? null;
}

function highlightEnd(highlight: SourceViewerHighlight | null | undefined): number | null {
  if (!highlight) return null;
  return highlight.end_char ?? highlight.char_end ?? highlight.end ?? highlight.e ?? null;
}

export function highlightSourceText(
  text: string,
  highlight: SourceViewerHighlight | null | undefined,
  offset = 0,
): ReactNode {
  const start = highlightStart(highlight);
  const end = highlightEnd(highlight);
  if (!text || start === null || end === null) {
    return <span className="whitespace-pre-wrap">{text}</span>;
  }

  const relativeStart = start - offset;
  const relativeEnd = end - offset;
  if (relativeEnd <= 0 || relativeStart >= text.length) {
    return <span className="whitespace-pre-wrap">{text}</span>;
  }

  const safeStart = Math.max(0, Math.min(relativeStart, text.length));
  const safeEnd = Math.max(safeStart, Math.min(relativeEnd, text.length));
  if (safeStart === safeEnd) {
    return <span className="whitespace-pre-wrap">{text}</span>;
  }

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
  return highlightStart(highlight);
}

function getTableContext(table: SourceViewerTable): string | undefined {
  return (table.context ?? table.ctx ?? table.context_text) as string | undefined;
}

function getTableCaption(table: SourceViewerTable): string | undefined {
  return (table.caption ?? table.unit ?? table.u ?? table.caption_text) as string | undefined;
}

function getTableTitle(table: SourceViewerTable, index: number): string {
  const tableId = table.table_id ?? table.id;
  return tableId ? `Table ${String(tableId)}` : `Table ${index + 1}`;
}

function highlightedRowIndex(
  highlight: SourceViewerHighlight | null | undefined,
  rowRanges: SourceTextOffsetRange[],
): HighlightRowIndex {
  const start = highlightStart(highlight);
  const end = highlightEnd(highlight);
  if (start === null || end === null) return null;
  const index = rowRanges.findIndex((range) => start < range.end && end > range.start);
  return index === -1 ? null : index;
}

function structuredHighlightedRow(
  highlight: SourceViewerHighlight | null | undefined,
  rows: string[][],
  sourceText: string,
): HighlightRowIndex {
  const start = highlightStart(highlight);
  const end = highlightEnd(highlight);
  if (start === null || end === null) return null;

  for (let rowIndex = 0; rowIndex < rows.length; rowIndex += 1) {
    for (const cell of rows[rowIndex] ?? []) {
      const needle = cell.trim();
      if (needle.length < 2) continue;
      let from = 0;
      while (from <= start) {
        const found = sourceText.indexOf(needle, from);
        if (found === -1) break;
        if (found < end && found + needle.length > start) return rowIndex;
        from = found + 1;
      }
    }
  }
  return null;
}

function normalizeRows(rows: SourceViewerTable['rows']): string[][] {
  return (rows ?? []).map((row) =>
    Array.isArray(row)
      ? row.map((cell) => String(cell))
      : Object.values(row).map((cell) => String(cell)),
  );
}

export function formatSourceTable(
  table: SourceViewerTable,
  highlightedRow: HighlightRowIndex = null,
): ReactNode {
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
                <th key={i} scope="col" className="h-[40px] px-3 text-left text-[12px] font-medium bg-subtle border-b border-line whitespace-nowrap">
                  {String(header)}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.map((row, rowIndex) => {
            const cells = Array.isArray(row)
              ? row.map((cell) => String(cell))
              : Object.entries(row).map(([key, value]) => `${key}: ${String(value)}`);
            return (
              <tr key={rowIndex} className={rowIndex === highlightedRow ? 'hl' : undefined}>
                {cells.map((cell, cellIndex) => (
                  <td key={cellIndex} className="h-[40px] px-3 text-left border-b border-line whitespace-nowrap text-primary">
                    {cell}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function StructuredTable({
  title,
  caption,
  context,
  headers,
  rows,
  highlightedRow = null,
}: {
  title: string;
  caption?: string;
  context?: string;
  headers: string[];
  rows: string[][];
  highlightedRow?: HighlightRowIndex;
}): ReactNode {
  return (
    <div className="space-y-2">
      {context ? <p className="ctx">{context}</p> : null}
      <h3>{title}</h3>
      {caption ? <p className="u">{caption}</p> : null}
      {formatSourceTable({ headers, rows }, highlightedRow)}
    </div>
  );
}

function renderFlatTextBlocks(
  data: SourceViewerResponse,
  highlight: SourceViewerHighlight | null,
): ReactNode {
  const blocks = parseSourceText(data.text ?? '');
  if (blocks.length === 0) {
    return (
      <p className="ctx">{highlightSourceText(data.text ?? '', highlight)}</p>
    );
  }

  return (
    <div className="space-y-4">
      {blocks.map((block, index) => {
        if (block.type === 'heading') {
          return <h3 key={index}>{block.text}</h3>;
        }
        if (block.type === 'paragraph') {
          return (
            <p key={index} className="ctx">
              {highlightSourceText(block.text, highlight, block.start)}
            </p>
          );
        }
        const highlightedRow = highlightedRowIndex(highlight, block.rowRanges);
        return (
          <div key={index} className="space-y-2">
            {block.title ? <h3>{block.title}</h3> : null}
            {formatSourceTable({ headers: block.headers, rows: block.rows }, highlightedRow)}
          </div>
        );
      })}
    </div>
  );
}

export function SourceViewerContent({ data }: { data: SourceViewerResponse }) {
  const contentType = data.content_type ?? 'text';
  const highlight = data.highlight ?? null;

  if (contentType === 'table' && (data.table || (data.tables && data.tables.length > 0))) {
    const tables = data.tables && data.tables.length > 0 ? data.tables : [data.table!].filter(Boolean);

    return (
      <div className="space-y-4">
        {tables.map((table, index) => {
          const rows = normalizeRows(table.rows);
          return (
            <StructuredTable
              key={table.table_id ?? table.id ?? index}
              title={getTableTitle(table, index)}
              context={getTableContext(table)}
              caption={getTableCaption(table)}
              headers={table.headers ?? []}
              rows={rows}
              highlightedRow={structuredHighlightedRow(highlight, rows, data.text ?? '')}
            />
          );
        })}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {data.text ? renderFlatTextBlocks(data, highlight) : null}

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
            {data.tables.map((table, index) => {
              const rows = normalizeRows(table.rows);
              return (
                <StructuredTable
                  key={table.table_id ?? table.id ?? index}
                  title={getTableTitle(table, index)}
                  context={getTableContext(table)}
                  caption={getTableCaption(table)}
                  headers={table.headers ?? []}
                  rows={rows}
                  highlightedRow={structuredHighlightedRow(highlight, rows, data.text ?? '')}
                />
              );
            })}
          </div>
        </details>
      )}
    </div>
  );
}
