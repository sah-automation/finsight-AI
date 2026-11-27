/**
 * Unit tests for `chart-export.ts` — browser PNG/PDF export for `/charts`.
 *
 * Verifies the ADR-0010/0014 rules: opaque filenames (company name never in the
 * filename), complete export metadata, and a valid self-contained PDF 1.4.
 */

import { describe, expect, it } from 'vitest';

import {
  buildPdfDocument,
  chartExportFilename,
  downloadBlob,
  exportSheetLines,
  renderChartPdf,
  type ChartExportMeta,
  type ChartExportSheet,
} from './chart-export';

const meta: ChartExportMeta = {
  chartId: 'revenue_trend',
  companySlug: '3f9a1c02b7de', // pragma: allowlist secret
  companyName: 'Test Company',
  generatedAt: '2026-11-27T23:30:00Z',
  periodRange: 'Q4 2025 – Q3 2026',
  currency: 'USD',
  units: 'USD thousands',
  sources: [
    { title: 'Q3 Management Report', version: 'page 12, table 4' },
  ],
};

const sheet: ChartExportSheet = {
  title: 'Revenue trend',
  subtitle: 'USD thousands',
  summary: 'Revenue went from 4,310.7 in Q4 2025 to 4,820.5 in Q3 2026.',
  meta,
  tableHead: ['Quarter', 'Revenue'],
  rows: [['Q4 2025', '4,310.7'], ['Q3 2026', '4,820.5']],
};

describe('chartExportFilename', () => {
  it('builds the opaque filename from chart id, slug and UTC date', () => {
    // generatedAt 23:30Z on 2026-11-27 → local date may differ; filename uses UTC.
    expect(chartExportFilename(meta, 'png')).toBe(
      'chart-revenue_trend-3f9a1c02b7de-2026-11-27.png',
    );
    expect(chartExportFilename(meta, 'pdf')).toBe(
      'chart-revenue_trend-3f9a1c02b7de-2026-11-27.pdf',
    );
  });

  it('never includes the company name in the filename', () => {
    const nameMeta = { ...meta, companyName: 'Acme Corporation' };
    const name = chartExportFilename(nameMeta, 'png');
    expect(name).not.toContain('Acme');
    expect(name).not.toContain('corporation');
    expect(name).toContain(nameMeta.companySlug);
  });
});

describe('exportSheetLines', () => {
  it('contains every metadata field and no caller-supplied values are missing', () => {
    const lines = exportSheetLines(sheet);
    const text = lines.join('\n');
    expect(text).toContain('Revenue trend');
    expect(text).toContain('USD thousands');
    expect(text).toContain(
      'Revenue went from 4,310.7 in Q4 2025 to 4,820.5 in Q3 2026.',
    );
    expect(text).toContain('Company: Test Company');
    expect(text).toContain('Company ID: 3f9a1c02b7de');
    expect(text).toContain('Period: Q4 2025 – Q3 2026');
    expect(text).toContain('Currency: USD');
    expect(text).toContain('Units: USD thousands');
    expect(text).toContain('Generated: 2026-11-27T23:30:00.000Z');
    expect(text).toContain('Q3 Management Report, page 12, table 4');
  });
});

describe('buildPdfDocument', () => {
  const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xd9]); // fake SOI/EOI
  const pdf = buildPdfDocument({
    jpeg,
    imageWidth: 1280,
    imageHeight: 720,
    lines: ['Title', 'Subtitle', '', 'Summary line'],
  });

  it('starts with the PDF header and ends with EOF', () => {
    const text = new TextDecoder().decode(pdf);
    expect(text.startsWith('%PDF-1.4')).toBe(true);
    expect(text.endsWith('%%EOF\n')).toBe(true);
  });

  it('contains the metadata lines as escaped PDF strings', () => {
    const text = new TextDecoder().decode(pdf);
    expect(text).toContain('(Title)');
    expect(text).toContain('(Summary line)');
    expect(text).toContain('/DCTDecode');
  });

  it('has a self-consistent xref table (every offset points at its object)', () => {
    const bytes = pdf;
    const text = new TextDecoder().decode(bytes);

    // Locate the xref table.
    const xrefMatch = text.match(/xref\n0 (\d+)\n([\s\S]*?)\ntrailer/);
    expect(xrefMatch).not.toBeNull();
    const count = Number(xrefMatch![1]!); // total entries including object 0
    const entries = xrefMatch![2]!.trim().split('\n');
    expect(entries.length).toBe(count);

    // Object 0 is the free object; objects 1..(count-1) are real.
    for (let i = 1; i < count; i++) {
      const expectedOffset = Number(entries[i]!.split(' ')[0]!);
      const objMarker = `${i} 0 obj`;
      const actualOffset = text.indexOf(objMarker);
      expect(actualOffset).toBe(expectedOffset);
    }

    // trailer points at the root catalog.
    expect(text).toContain('/Root 1 0 R');
    expect(text).toContain(`/Size ${count}`);
  });
});

describe('renderChartPdf', () => {
  it('rejects with a clear error when canvas is unavailable', async () => {
    // jsdom has no canvas 2D context → should reject, never hang.
    await expect(
      renderChartPdf(sheet, null),
    ).rejects.toThrow(/canvas/i);
  });
});

describe('downloadBlob', () => {
  it('is safe to call without a DOM', () => {
    expect(() => downloadBlob(new Blob([], { type: 'text/plain' }), 'x.txt')).not.toThrow();
  });
});
