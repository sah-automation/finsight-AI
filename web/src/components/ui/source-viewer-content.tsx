'use client';

import type { ReactNode } from 'react';

import type {
  SourceViewerHighlight,
  SourceViewerResponse,
  SourceViewerTable,
} from '@/lib/api/events';

const RIGHT_ALIGNED_COLUMNS = new Set(['number', 'percent', 'currency']);

function highlightStart(highlight: SourceViewerHighlight | null | undefined): number | null {
  if (highlight?.highlight_type !== 'text') return null;
  return typeof highlight.start_char === 'number' ? highlight.start_char : null;
}

function highlightEnd(highlight: SourceViewerHighlight | null | undefined): number | null {
  if (highlight?.highlight_type !== 'text') return null;
  return typeof highlight.end_char === 'number' ? highlight.end_char : null;
}

/**
 * Highlight the cited UTF-16 range inside one block's text.
 *
 * Offsets on the wire are absolute in the normalized source text, while block
 * text starts at `block.start_char`, so subtract the block origin here.
 */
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

  return (
    <span className="whitespace-pre-wrap">
      {text.slice(0, safeStart)}
      <mark tabIndex={0} className="bg-highlight px-1 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 focus-visible:ring-offset-surface">
        {text.slice(safeStart, safeEnd)}
      </mark>
      {text.slice(safeEnd)}
    </span>
  );
}

export function sourceHighlightStart(highlight: SourceViewerHighlight | null | undefined): number | null {
  return highlightStart(highlight);
}

function columnClass(columnType: string | undefined): string {
  const numeric = columnType !== undefined && RIGHT_ALIGNED_COLUMNS.has(columnType);
  return numeric ? 'num text-right' : 'text-left';
}

function tableTitle(table: SourceViewerTable, index: number): string {
  const raw = (table.title ?? table.sheet_name ?? table.table_id ?? '').trim();
  if (/^table[-_\s]?\d+$/i.test(raw) || /^\d+$/.test(raw)) {
    return `Table ${raw.replace(/^table[-_\s]?/i, '')}`;
  }
  return raw || `Table ${index + 1}`;
}

function tableCaption(table: SourceViewerTable): string | null {
  const parts: string[] = [];
  if (table.units) parts.push(`Units: ${table.units}`);
  if (table.currency) parts.push(`Currency: ${table.currency}`);
  return parts.length > 0 ? parts.join(' · ') : null;
}

function rowRangeLabel(table: SourceViewerTable): string | null {
  if (!table.rows_truncated) return null;
  const first = table.row_offset + 1;
  const last = table.row_offset + table.rows.length;
  return `Rows ${first}-${last} of ${table.total_rows}`;
}

function matchingTableHighlight(
  highlight: SourceViewerHighlight | null,
  tableId: string,
): SourceViewerHighlight | null {
  return highlight?.highlight_type === 'table' && highlight.table_id === tableId
    ? highlight
    : null;
}

/** Renders a v1 table using column_types for alignment and notes outside data rows. */
export function formatSourceTable(
  table: SourceViewerTable,
  highlight: SourceViewerHighlight | null = null,
): ReactNode {
  const { headers, rows, column_types: columnTypes, notes } = table;
  const tableHighlight = matchingTableHighlight(highlight, table.table_id);
  const isHeaderCited =
    tableHighlight?.region === 'header' &&
    (tableHighlight.col_index === null || tableHighlight.col_index === undefined);
  const citedCellIndex =
    tableHighlight?.region === 'row' &&
    tableHighlight.col_index !== null &&
    tableHighlight.col_index !== undefined
      ? tableHighlight.col_index
      : null;
  const fullSpan = headers.length || Math.max(1, ...rows.map((row) => row.length));

  return (
    <div className="fig">
      <table className="min-w-full border-collapse text-sm">
        {headers.length > 0 && (
          <thead>
            <tr>
              {headers.map((header, i) => {
                const cited =
                  isHeaderCited || tableHighlight?.region === 'header' && tableHighlight.col_index === i;
                return (
                  <th
                    key={i}
                    scope="col"
                    className={`h-[40px] px-3 text-[12px] font-medium bg-subtle border-b border-line whitespace-nowrap ${columnClass(columnTypes[i])} ${cited ? 'hl' : ''}`}
                  >
                    {header}
                  </th>
                );
              })}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.map((row, rowIndex) => {
            const citedRow =
              tableHighlight?.region === 'row' &&
              tableHighlight.row_index === rowIndex &&
              citedCellIndex === null;
            return (
              <tr key={rowIndex} className={citedRow ? 'hl' : undefined}>
                {row.map((cell, cellIndex) => (
                  <td
                    key={cellIndex}
                    colSpan={row.length === 1 ? fullSpan : undefined}
                    className={`h-[40px] px-3 border-b border-line whitespace-nowrap text-primary ${columnClass(columnTypes[cellIndex])} ${citedCellIndex === cellIndex && tableHighlight?.row_index === rowIndex ? 'hl' : ''}`}
                  >
                    {cell}
                  </td>
                ))}
              </tr>
            );
          })}
          {notes.map((note, noteIndex) => {
            const citedNote = tableHighlight?.region === 'note';
            return (
              <tr key={`note-${noteIndex}`} className={citedNote ? 'hl' : undefined}>
                <td colSpan={fullSpan} className="px-3 py-2 border-b border-line text-[12px] text-muted whitespace-pre-wrap">
                  {note}
                </td>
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
  table,
  highlight,
}: {
  title: string;
  caption: string | null;
  table: SourceViewerTable;
  highlight: SourceViewerHighlight | null;
}): ReactNode {
  const rowRange = rowRangeLabel(table);
  return (
    <div className="space-y-2">
      <h3 className="text-[14px] leading-5 font-semibold text-primary">{title}</h3>
      {caption ? <p className="text-[12px] leading-5 text-muted">{caption}</p> : null}
      {formatSourceTable(table, highlight)}
      {rowRange ? <p className="text-[12px] text-secondary">{rowRange}</p> : null}
    </div>
  );
}

type SourceViewerBlock =
  | { block_type: 'paragraph'; text: string; start_char: number; end_char: number }
  | { block_type: 'heading'; level: 1 | 2 | 3; text: string; start_char: number; end_char: number }
  | { block_type: 'table'; table_id: string; start_char: number; end_char: number };

function renderBlock(block: SourceViewerBlock, index: number, tablesById: Map<string, { table: SourceViewerTable; index: number }>, highlight: SourceViewerHighlight | null): ReactNode {
  if (block.block_type === 'paragraph') {
    return (
      <p key={`block-${index}`} className="text-[14px] leading-6 text-secondary whitespace-pre-wrap">
        {highlightSourceText(block.text, highlight, block.start_char)}
      </p>
    );
  }

  if (block.block_type === 'heading') {
    const level = block.level;
    if (level === 1) {
      return (
        <h2 key={`block-${index}`} className="text-[14px] leading-5 font-semibold text-primary">
          {highlightSourceText(block.text, highlight, block.start_char)}
        </h2>
      );
    }
    if (level === 2) {
      return (
        <h3 key={`block-${index}`} className="text-[14px] leading-5 font-semibold text-primary">
          {highlightSourceText(block.text, highlight, block.start_char)}
        </h3>
      );
    }
    return (
      <h4 key={`block-${index}`} className="text-[14px] leading-5 font-semibold text-primary">
        {highlightSourceText(block.text, highlight, block.start_char)}
      </h4>
    );
  }

  // block_type === 'table'
  const entry = tablesById.get(block.table_id);
  if (!entry) return null;
  return (
    <StructuredTable
      key={`table-${block.table_id}-${index}`}
      title={tableTitle(entry.table, entry.index)}
      caption={tableCaption(entry.table)}
      table={entry.table}
      highlight={matchingTableHighlight(highlight, entry.table.table_id)}
    />
  );
}

export function SourceViewerContent({ data }: { data: SourceViewerResponse }): ReactNode {
  const highlight = data.highlight ?? null;
  const tablesById = new Map(data.tables.map((table, index) => [table.table_id, { table, index }]));

  return (
    <div className="space-y-4">
      {data.blocks.map((block, index) =>
        renderBlock(block as SourceViewerBlock, index, tablesById, highlight)
      )}
    </div>
  );
}
