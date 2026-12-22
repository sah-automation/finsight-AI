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

/** Nullish API cells render empty rather than as literal "null"/"undefined". */
function asCell(value: unknown): string {
  return value === null || value === undefined ? '' : String(value);
}

function asStrings(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map(asCell);
}

function asRows(value: unknown): string[][] {
  if (!Array.isArray(value)) return [];
  return value.map((row) => {
    if (Array.isArray(row)) return asStrings(row);
    return Object.values(asRecord(row) ?? {}).map(asCell);
  });
}

const NUMERIC_CELL = /^(?:[+$€£−-]?\d[\d,]*(?:\.\d+)?%?|\(\s*[+$€£−-]?\d[\d,]*(?:\.\d+)?%?\s*\))$/;

/** Detect numeric-looking display values for tabular alignment only; values are never changed. */
export function isNumericSourceCell(value: string): boolean {
  return NUMERIC_CELL.test(value.trim());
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

function normalizeLine(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function tableRowMarkers(table: SourceViewerTable): Set<string> {
  const markers = new Set<string>();
  const { headers, rows } = resolveSourceTable(table);
  const addRow = (cells: string[]) => {
    const trimmed = cells.map((c) => asCell(c).trim());
    const present = trimmed.filter(Boolean);
    if (present.length === 0) return;
    for (const parts of [present, trimmed]) {
      markers.add(normalizeLine(parts.join(' ')));
      markers.add(normalizeLine(parts.join('\t')));
      markers.add(normalizeLine(parts.join(' | ')));
      markers.add(normalizeLine(parts.join(',')));
      markers.add(normalizeLine(parts.join(';')));
    }
  };
  if (headers.length > 0) addRow(headers);
  for (const row of rows) addRow(row);
  return markers;
}

function tableCellMarkers(table: SourceViewerTable): Set<string> {
  const markers = new Set<string>();
  const { headers, rows } = resolveSourceTable(table);
  for (const cell of [...headers, ...rows.flat()]) {
    const value = normalizeLine(asCell(cell));
    if (value) markers.add(value);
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
  const rowMarkers = new Set<string>();
  const cellMarkers = new Set<string>();
  for (const table of tables) {
    for (const m of tableRowMarkers(table)) rowMarkers.add(m);
    for (const m of tableCellMarkers(table)) cellMarkers.add(m);
  }
  if (rowMarkers.size === 0 && cellMarkers.size === 0) return text;

  const lines = text.split('\n');
  const blank = new Array<boolean>(lines.length).fill(false);

  // Pass 1: exact row-line matches (tab/space/pipe joined rows).
  for (let i = 0; i < lines.length; i++) {
    const normalized = normalizeLine(lines[i] ?? '');
    if (normalized && rowMarkers.has(normalized)) blank[i] = true;
  }

  // Pass 2: verticalized tables where each cell is on its own line.
  // Only blank a cell line when it sits inside a run of >=2 table-cell lines,
  // to avoid deleting normal prose that happens to equal a cell value.
  let i = 0;
  while (i < lines.length) {
    const normalized = normalizeLine(lines[i] ?? '');
    const isCell = normalized.length > 0 && cellMarkers.has(normalized) && !blank[i];
    if (!isCell) { i++; continue; }
    let j = i;
    while (j < lines.length) {
      const n = normalizeLine(lines[j] ?? '');
      if (n.length === 0) { j++; continue; } // allow blank lines inside a run
      if (cellMarkers.has(n) || rowMarkers.has(n)) { j++; continue; }
      break;
    }
    const run = lines.slice(i, j).filter((l) => normalizeLine(l).length > 0);
    if (run.length >= 2) {
      for (let k = i; k < j; k++) blank[k] = true;
    }
    i = j + 1;
  }

  return lines
    .map((line, idx) => (blank[idx] ? ' '.repeat(line.length) : line))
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
