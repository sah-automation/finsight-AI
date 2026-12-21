/**
 * Normalizes the table shapes returned by the source-viewer API.
 *
 * Live chunk citations nest headers and rows under `payload` (also exposed as
 * `data`, `structured` and `json`), while table citations put them at the top
 * level. Rendering must accept both without losing the table structure.
 */

import type { SourceViewerTable } from '@/lib/api/events';

export interface SourceTableShape {
  headers: string[];
  rows: string[][];
}

export interface SourceProseSegment {
  text: string;
  start: number;
}

const NESTED_KEYS = ['payload', 'data', 'structured', 'json'] as const;

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function asStrings(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((cell) => String(cell));
}

function asRows(value: unknown): string[][] {
  if (!Array.isArray(value)) return [];
  return value.map((row) => {
    if (Array.isArray(row)) return asStrings(row);
    return Object.values(asRecord(row) ?? {}).map((cell) => String(cell));
  });
}

function shapeFrom(value: unknown): SourceTableShape {
  const record = asRecord(value);
  if (!record) return { headers: [], rows: [] };
  return { headers: asStrings(record.headers), rows: asRows(record.rows) };
}

/** Resolve headers and rows from either the top-level or nested table payload. */
export function resolveSourceTable(table: SourceViewerTable): SourceTableShape {
  const direct = shapeFrom(table);
  if (direct.headers.length > 0 || direct.rows.length > 0) return direct;
  for (const key of NESTED_KEYS) {
    const nested = shapeFrom(asRecord(table)?.[key]);
    if (nested.headers.length > 0 || nested.rows.length > 0) return nested;
  }
  return { headers: [], rows: [] };
}

function lineMarkers(tables: readonly SourceViewerTable[]): Set<string> {
  const markers = new Set<string>();
  for (const table of tables) {
    const { headers, rows } = resolveSourceTable(table);
    for (const cell of [...headers, ...rows.flat()]) {
      const value = cell.trim();
      if (value) markers.add(value);
    }
    const headerLine = headers.filter((cell) => cell.trim()).join(' ');
    if (headerLine) markers.add(headerLine);
    for (const row of rows) {
      const rowLine = row.filter((cell) => cell.trim()).join(' ');
      if (rowLine) markers.add(rowLine);
    }
  }
  return markers;
}

/**
 * Blank out lines that are already represented by a structured table.
 *
 * Blanked lines keep their exact length so highlight character offsets from
 * the API still line up with the remaining prose.
 */
export function removeTableLines(text: string, tables: readonly SourceViewerTable[]): string {
  const markers = lineMarkers(tables);
  if (markers.size === 0) return text;
  return text
    .split('\n')
    .map((line) => (markers.has(line.trim()) ? ' '.repeat(line.length) : line))
    .join('\n');
}

/** Split prose into paragraphs while preserving each paragraph's text offset. */
export function sourceProseSegments(text: string): SourceProseSegment[] {
  const segments: SourceProseSegment[] = [];
  let offset = 0;
  let current: { first: number; last: number } | null = null;

  for (const line of text.split('\n')) {
    const start = offset;
    const end = start + line.length;
    offset = end + 1;
    if (!line.trim()) {
      if (current) {
        segments.push({ text: text.slice(current.first, current.last), start: current.first });
        current = null;
      }
      continue;
    }
    if (!current) current = { first: start, last: end };
    else current.last = end;
  }

  if (current) {
    segments.push({ text: text.slice(current.first, current.last), start: current.first });
  }
  return segments;
}
