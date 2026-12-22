'use client';

import type { ReactNode } from 'react';

import { parseSourceText, type SourceTextOffsetRange } from '@/components/ui/source-text-blocks';
import {
  isNumericSourceCell,
  removeTableLines,
  resolveSourceTable,
  sourceProseSegments,
} from '@/components/ui/source-table-shape';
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

function metadataName(table: SourceViewerTable): string | undefined {
  const payload = (table.payload ?? table.data ?? table.structured ?? table.json) as Record<string, unknown> | undefined;
  const meta = (payload?.metadata ?? (table as Record<string, unknown>).metadata) as Record<string, unknown> | undefined;
  const candidates = [
    meta?.title, meta?.name, meta?.sheet, meta?.sheet_name, meta?.worksheet,
    payload?.title, payload?.name,
  ];
  for (const c of candidates) {
    if (typeof c === 'string' && c.trim()) return c.trim();
  }
  return undefined;
}

function getTableTitle(table: SourceViewerTable, index: number): string {
  const meta = metadataName(table);
  if (meta) return meta;
  const tableId = table.table_id ?? table.id;
  if (tableId) {
    const raw = String(tableId).trim();
    // avoid "Table table-1" noise; keep meaningful names, normalize generic ids
    if (/^table[-_\s]?\d+$/i.test(raw)) return `Table ${raw.replace(/^table[-_\s]?/i, '')}`;
    if (/^\d+$/.test(raw)) return `Table ${raw}`;
    return raw;
  }
  return `Table ${index + 1}`;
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

export function formatSourceTable(
  table: SourceViewerTable,
  highlightedRow: HighlightRowIndex = null,
): ReactNode {
  const { headers, rows } = resolveSourceTable(table);

  if (!headers.length && !rows.length) {
    return <pre className="text-xs text-secondary whitespace-pre-wrap">{table.text ?? ''}</pre>;
  }

  // One-cell note/summary rows span the whole table; without headers, use the widest row.
  const fullSpan = headers.length || Math.max(1, ...rows.map((row) => row.length));

  return (
    <div className="fig">
      <table className="min-w-full border-collapse text-sm">
        {headers.length > 0 && (
          <thead>
            <tr>
              {headers.map((header, i) => (
                <th key={i} scope="col" className="h-[40px] px-3 text-left text-[12px] font-medium bg-subtle border-b border-line whitespace-nowrap">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex} className={rowIndex === highlightedRow ? 'hl' : undefined}>
              {row.map((cell, cellIndex) => {
                const numeric = isNumericSourceCell(cell);
                return (
                  <td
                    key={cellIndex}
                    colSpan={row.length === 1 ? fullSpan : undefined}
                    className={`h-[40px] px-3 border-b border-line whitespace-nowrap text-primary ${numeric ? 'num text-right' : 'text-left'}`}
                  >
                    {cell}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StructuredTable({
  title,
  caption,
  context,
  table,
  highlightedRow = null,
}: {
  title: string;
  caption?: string;
  context?: string;
  table: SourceViewerTable;
  highlightedRow?: HighlightRowIndex;
}): ReactNode {
  return (
    <div className="space-y-2">
      {context ? <p className="text-[12px] leading-5 text-muted">{context}</p> : null}
      <h3 className="text-[14px] leading-5 font-semibold text-primary">{title}</h3>
      {caption ? <p className="text-[12px] leading-5 text-muted">{caption}</p> : null}
      {formatSourceTable(table, highlightedRow)}
    </div>
  );
}

function looksLikeSourceHeading(text: string): boolean {
  const value = text.trim();
  if (!value || value.length > 90) return false;
  if (/[.!?;:]$/.test(value)) return false;
  if (value.includes('\t') || value.includes('|')) return false;
  // Avoid turning data-like numeric lines into headings (same guard as source-text-blocks.ts).
  if (/^[−-]?\d[\d,./-]*$/.test(value)) return false;
  if (/^[$€£−-]?\d/.test(value)) return false;
  const words = value.split(/\s+/).filter(Boolean);
  if (words.length === 0 || words.length > 10) return false;
  // common document labels/headings
  if (/^(sheet|page|table|section|notes?)\s*[:\-]/i.test(value)) return false;
  return true;
}

function looksLikeMetaLine(text: string): boolean {
  const value = text.trim();
  return /^(sheet|page|period|currency|prepared by|status|source|version|date|as of)\s*[:\-]/i.test(value);
}

function renderProseText(
  text: string,
  highlight: SourceViewerHighlight | null,
  offset: number,
  key: number,
): ReactNode {
  const trimmed = text.trim();
  if (!trimmed) return null;
  if (looksLikeMetaLine(trimmed)) {
    return (
      <p key={key} className="text-[12px] leading-5 text-muted">
        {highlightSourceText(text, highlight, offset)}
      </p>
    );
  }
  if (looksLikeSourceHeading(trimmed)) {
    return (
      <h3 key={key} className="text-[14px] leading-5 font-semibold text-primary">
        {highlightSourceText(text, highlight, offset)}
      </h3>
    );
  }
  return (
    <p key={key} className="text-[14px] leading-6 text-secondary whitespace-pre-wrap">
      {highlightSourceText(text, highlight, offset)}
    </p>
  );
}

function renderSourceProse(
  text: string,
  highlight: SourceViewerHighlight | null,
): ReactNode {
  const segments = sourceProseSegments(text);
  if (segments.length === 0) return null;
  return (
    <div className="space-y-3">
      {segments.map((segment, index) => renderProseText(segment.text, highlight, segment.start, index))}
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
      <p className="text-[14px] leading-6 text-secondary whitespace-pre-wrap">{highlightSourceText(data.text ?? '', highlight)}</p>
    );
  }

  return (
    <div className="space-y-4">
      {blocks.map((block, index) => {
        if (block.type === 'heading') {
          return (
            <h3 key={index} className="text-[14px] leading-5 font-semibold text-primary">
              {highlightSourceText(block.text, highlight, block.start)}
            </h3>
          );
        }
        if (block.type === 'paragraph') {
          const trimmed = block.text.trim();
          if (looksLikeMetaLine(trimmed)) {
            return (
              <p key={index} className="text-[12px] leading-5 text-muted whitespace-pre-wrap">
                {highlightSourceText(block.text, highlight, block.start)}
              </p>
            );
          }
          return (
            <p key={index} className="text-[14px] leading-6 text-secondary whitespace-pre-wrap">
              {highlightSourceText(block.text, highlight, block.start)}
            </p>
          );
        }
        const highlightedRow = highlightedRowIndex(highlight, block.rowRanges);
        return (
          <div key={index} className="space-y-2">
            {block.title ? <h3 className="text-[14px] leading-5 font-semibold text-primary">{block.title}</h3> : null}
            {formatSourceTable({ headers: block.headers, rows: block.rows }, highlightedRow)}
          </div>
        );
      })}
    </div>
  );
}

function hasRenderableTable(table: SourceViewerTable): boolean {
  const { headers, rows } = resolveSourceTable(table);
  return headers.length > 0 || rows.length > 0;
}

export function SourceViewerContent({ data }: { data: SourceViewerResponse }) {
  const highlight = data.highlight ?? null;
  const rawTables =
    data.tables && data.tables.length > 0
      ? data.tables
      : data.table
        ? [data.table]
        : [];
  // Keep only tables that can actually render as structured tables.
  const tables = rawTables.filter(hasRenderableTable);

  if (tables.length === 0) {
    return (
      <div className="space-y-4">
        {data.text ? renderFlatTextBlocks(data, highlight) : null}
      </div>
    );
  }

  const prose = removeTableLines(data.text ?? '', tables);

  return (
    <div className="space-y-4">
      {prose.trim() ? renderSourceProse(prose, highlight) : null}
      {tables.map((table, index) => {
        const { rows } = resolveSourceTable(table);
        return (
          <StructuredTable
            key={table.table_id ?? table.id ?? index}
            title={getTableTitle(table, index)}
            context={getTableContext(table)}
            caption={getTableCaption(table)}
            table={table}
            highlightedRow={structuredHighlightedRow(highlight, rows, data.text ?? '')}
          />
        );
      })}
    </div>
  );
}
