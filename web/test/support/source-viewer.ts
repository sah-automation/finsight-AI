/** Builders for v1 source-viewer contract payloads used across web tests. */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import type {
  SourceViewerHighlight,
  SourceViewerResponse,
  SourceViewerTable,
} from '@/lib/api/events';
import { findRepoRoot } from './files';

export function v1Table(overrides: Partial<SourceViewerTable> = {}): SourceViewerTable {
  return {
    table_id: 'table-1',
    headers: ['Column A', 'Column B'],
    rows: [
      ['Row 1 Col A', 'Row 1 Col B'],
      ['Row 2 Col A', 'Row 2 Col B'],
    ],
    column_types: ['text', 'text'],
    notes: [],
    title: null,
    units: null,
    currency: null,
    needs_review: false,
    needs_review_reason: null,
    row_offset: 0,
    total_rows: 2,
    rows_truncated: false,
    page_number: 3,
    page_count: 12,
    sheet_name: null,
    ...overrides,
  };
}

export function v1Response(overrides: Partial<SourceViewerResponse> = {}): SourceViewerResponse {
  return {
    schema_version: 1,
    status: 'available',
    document_id: 'doc-1',
    document_title: 'Test Document',
    document_version: 'v2',
    version_number: 2,
    page_number: 3,
    page_count: 12,
    sheet_name: null,
    category: 'Budget',
    period: '2025-Q1',
    document_status: 'final',
    needs_review: false,
    needs_review_reason: null,
    newer_version_available: false,
    newer_version_id: null,
    original_available: true,
    citation_locator: null,
    blocks: [
      {
        block_type: 'paragraph',
        text: 'The quick brown fox jumps over the lazy dog.',
        start_char: 0,
        end_char: 44,
      },
    ],
    tables: [],
    highlight: null,
    ...overrides,
  };
}

export function textHighlight(start: number, end: number): SourceViewerHighlight {
  return {
    highlight_type: 'text',
    start_char: start,
    end_char: end,
    table_id: null,
    region: null,
    row_index: null,
    col_index: null,
  };
}

export function tableHighlight(
  overrides: Partial<SourceViewerHighlight> = {},
): SourceViewerHighlight {
  return {
    highlight_type: 'table',
    start_char: null,
    end_char: null,
    table_id: 'table-1',
    region: 'row',
    row_index: 0,
    col_index: null,
    ...overrides,
  };
}

/** Load one of the shared A1 JSON fixtures from tests/fixtures/source_viewer/. */
export function v1Fixture(name: string): SourceViewerResponse {
  return JSON.parse(
    readFileSync(
      join(findRepoRoot(), 'tests', 'fixtures', 'source_viewer', `${name}.json`),
      'utf8',
    ),
  ) as SourceViewerResponse;
}
