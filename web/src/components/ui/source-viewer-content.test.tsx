import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { SourceViewerContent } from '@/components/ui/source-viewer-content';
import { tableHighlight, textHighlight, v1Fixture, v1Response, v1Table, tableRefBlock } from '../../../test/support/source-viewer';
import { applyResolvedRule, parseRules, customProperties } from '../../../test/support/css';
import { findRepoRoot } from '../../../test/support/files';

describe('SourceViewerContent v1 block rendering', () => {
  it('renders table-like lines in an old paragraph block as plain text, never guessing a table', () => {
    const paragraphText = 'Description | Qty | Unit price | Amount\nWidget | 2 | 100 | 200';
    const data = v1Response({
      blocks: [{ block_type: 'paragraph', text: paragraphText, start_char: 0, end_char: paragraphText.length }],
      tables: [],
      highlight: textHighlight(0, 11),
    });

    const { container } = render(<SourceViewerContent data={data} />);

    expect(screen.queryByRole('table')).toBeNull();
    expect(container.textContent).toBe(paragraphText);
    expect(screen.getByText('Description').tagName).toBe('MARK');
  });

  it('renders an old/unstructured document from its single paragraph block', () => {
    const { container } = render(
      <SourceViewerContent data={v1Fixture('old_doc_single_paragraph')} />,
    );

    expect(container.textContent).toContain('Revenue grew 12% in Q4.');
    expect(screen.queryByRole('table')).toBeNull();
    expect(screen.getByText('12% in Q4').tagName).toBe('MARK');
  });

  it('subtracts block.start_char from absolute UTF-16 highlight offsets', () => {
    const data = v1Response({
      blocks: [
        { block_type: 'paragraph', text: 'Header\n', start_char: 0, end_char: 7 },
        { block_type: 'paragraph', text: 'Total revenue is 416.', start_char: 7, end_char: 28 },
      ],
      highlight: textHighlight(13, 20),
    });

    const { container } = render(<SourceViewerContent data={data} />);

    expect(screen.getByText('revenue').tagName).toBe('MARK');
    expect(container.textContent).toContain('Total revenue is 416.');
  });

  it('renders the ordered block stream: prose, table, then prose', () => {
    const table = v1Table({
      table_id: 'ratios',
      headers: ['Metric', 'FY2025'],
      rows: [['Gross margin', '42.5%']],
      column_types: ['text', 'percent'],
    });
    const data = v1Response({
      blocks: [
        { block_type: 'paragraph', text: 'Intro.', start_char: 0, end_char: 6 },
        tableRefBlock('ratios', 6, 6),
        { block_type: 'paragraph', text: 'Closing note.', start_char: 6, end_char: 19 },
      ],
      tables: [table],
    });

    render(<SourceViewerContent data={data} />);

    const container = document.querySelector('.space-y-4');
    const elements = Array.from(container?.children ?? []);
    expect(elements).toHaveLength(3);
    expect(elements[0]?.textContent).toBe('Intro.');
    expect(elements[1]?.querySelector('table')).not.toBeNull();
    expect(elements[2]?.textContent).toBe('Closing note.');
  });

  it('renders a table from the shared key ratios fixture with the cited header highlighted', () => {
    render(<SourceViewerContent data={v1Fixture('key_ratios_percent_only')} />);

    expect(screen.getByText('Key ratios for FY2025.')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'FY2025' })).toHaveClass('hl');
    expect(screen.getByRole('columnheader', { name: 'Metric' })).not.toHaveClass('hl');
    expect(screen.getByRole('cell', { name: '0.0384615384615385%' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '0.0384615384615385%' })).toHaveClass('num');
  });

  it('highlights the cited row relative to the sent window', () => {
    const table = v1Table({
      row_offset: 10,
      total_rows: 30,
      rows_truncated: true,
      rows: [['Salaries', '500000'], ['Travel', '30000']],
      headers: ['Item', 'Amount'],
      column_types: ['text', 'currency'],
    });
    const data = v1Response({
      blocks: [tableRefBlock(table.table_id, 0, 0)],
      tables: [table],
      highlight: tableHighlight({ region: 'row', row_index: 1, col_index: null }),
    });

    render(<SourceViewerContent data={data} />);

    expect(screen.getByRole('cell', { name: 'Travel' }).closest('tr')).toHaveClass('hl');
    expect(screen.getByRole('cell', { name: 'Salaries' }).closest('tr')).not.toHaveClass('hl');
    expect(screen.getByText('Rows 11-12 of 30')).toBeInTheDocument();
  });

  it('shows note highlight, sheet title and row range for a truncated Excel fixture', () => {
    render(<SourceViewerContent data={v1Fixture('excel_budget_with_note')} />);

    expect(screen.getByRole('heading', { name: 'Budget FY26' })).toBeInTheDocument();
    expect(screen.getByText('Rows 1-2 of 4')).toBeInTheDocument();
    const noteCell = screen.getByText('Prepared by Finance.');
    expect(noteCell.closest('tr')).toHaveClass('hl');
    expect(noteCell).toHaveAttribute('colspan', '3');
  });

  it('aligns cells by column_types (number/percent/currency right, text/date left)', () => {
    const table = v1Table({
      headers: ['Label', 'Date', 'Amount', 'Share'],
      rows: [['Revenue', '2026-01-31', '1250000', '42.5%']],
      column_types: ['text', 'date', 'number', 'percent'],
    });
    const data = v1Response({
      blocks: [tableRefBlock(table.table_id, 0, 0)],
      tables: [table],
    });

    render(<SourceViewerContent data={data} />);

    const right = ['1250000', '42.5%'].map((name) => screen.getByRole('cell', { name }));
    const left = ['Revenue', '2026-01-31'].map((name) => screen.getByRole('cell', { name }));
    for (const cell of right) expect(cell).toHaveClass('num');
    for (const cell of left) expect(cell).not.toHaveClass('num');

    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    const restoreAlign = applyResolvedRule(css, '.fig td.num');
    const restoreTabular = applyResolvedRule(css, '.num');
    expect(restoreAlign, 'globals.css must right-align numeric table cells').toBeTypeOf('function');
    expect(restoreTabular, 'globals.css must set tabular numbers').toBeTypeOf('function');
    try {
      for (const cell of right) {
        expect(getComputedStyle(cell).textAlign).toBe('right');
        expect(getComputedStyle(cell).fontVariantNumeric).toBe('tabular-nums');
      }
      for (const cell of left) expect(getComputedStyle(cell).textAlign).not.toBe('right');
    } finally {
      restoreAlign?.();
      restoreTabular?.();
    }
  });

  it('paints every cited table cell with the global highlight rule', () => {
    const table = v1Table({
      headers: ['Ratio', 'FY2025', 'FY2024'],
      rows: [['Gross margin', '46.9%', '46.2%'], ['Net margin', '26.9%', '24.0%']],
      column_types: ['text', 'percent', 'percent'],
    });
    const data = v1Response({
      blocks: [tableRefBlock(table.table_id, 0, 0)],
      tables: [table],
      highlight: tableHighlight({ region: 'row', row_index: 0, col_index: null }),
    });

    render(<SourceViewerContent data={data} />);

    const citedRow = screen.getByRole('cell', { name: 'Gross margin' }).closest('tr');
    expect(citedRow).toHaveClass('hl');
    const citedCells = Array.from(citedRow?.querySelectorAll('td') ?? []);
    expect(citedCells).toHaveLength(3);

    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    const restore = applyResolvedRule(css, '.fig tr.hl td');
    expect(restore, 'globals.css must style .fig tr.hl td').toBeTypeOf('function');
    try {
      for (const cell of citedCells) {
        expect(getComputedStyle(cell).backgroundColor).toBe('rgb(255, 243, 163)');
        expect(getComputedStyle(cell).fontWeight).toBe('500');
      }
      expect(getComputedStyle(screen.getByRole('cell', { name: 'Net margin' })).backgroundColor).toBe(
        'rgba(0, 0, 0, 0)',
      );
    } finally {
      restore?.();
    }
  });

  it('shows units and currency captions without guessing them from prose', () => {
    const table = v1Table({ units: 'USD millions', currency: 'USD' });
    render(
      <SourceViewerContent
        data={v1Response({
          blocks: [tableRefBlock(table.table_id, 0, 0)],
          tables: [table],
        })}
      />,
    );

    expect(screen.getByText('Units: USD millions · Currency: USD')).toBeInTheDocument();
  });

  it('highlights the cited column header', () => {
    const table = v1Table();
    const data = v1Response({
      blocks: [tableRefBlock(table.table_id, 0, 0)],
      tables: [table],
      highlight: tableHighlight({ region: 'header', row_index: null, col_index: 1 }),
    });

    render(<SourceViewerContent data={data} />);

    expect(screen.getByRole('columnheader', { name: 'Column B' })).toHaveClass('hl');
    expect(screen.getByRole('columnheader', { name: 'Column A' })).not.toHaveClass('hl');
    expect(document.querySelector('tr.hl')).toBeNull();
  });

  it('marks only the cited cell in yellow when a table locator names a cell', () => {
    const table = v1Table({
      table_id: 'ratios',
      headers: ['Metric', 'FY2025'],
      rows: [['Gross margin', '42.5%'], ['Net margin', '12.0%']],
      column_types: ['text', 'percent'],
    });
    const data = v1Response({
      blocks: [tableRefBlock(table.table_id, 0, 0)],
      tables: [table],
      highlight: tableHighlight({
        table_id: table.table_id,
        region: 'row',
        row_index: 1,
        col_index: 0,
      }),
    });

    render(<SourceViewerContent data={data} />);

    const citedCell = screen.getByRole('cell', { name: 'Net margin' });
    expect(citedCell).toHaveClass('hl');
    expect(citedCell.closest('tr')).not.toHaveClass('hl');
    expect(screen.getByRole('cell', { name: '12.0%' })).not.toHaveClass('hl');

    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    const restore = applyResolvedRule(css, '.fig td.hl');
    expect(restore, 'globals.css must style .fig td.hl').toBeTypeOf('function');
    try {
      expect(getComputedStyle(citedCell).backgroundColor).toBe('rgb(255, 243, 163)');
      expect(getComputedStyle(screen.getByRole('cell', { name: '12.0%' })).backgroundColor).toBe(
        'rgba(0, 0, 0, 0)',
      );
    } finally {
      restore?.();
    }
  });

  it('renders cited text in a yellow mark backed by the highlight token', () => {
    const data = v1Response({
      blocks: [{ block_type: 'paragraph', text: 'Steel rods are priced per ton.', start_char: 0, end_char: 30 }],
      tables: [],
      highlight: textHighlight(0, 30),
    });

    render(<SourceViewerContent data={data} />);

    const mark = screen.getByText('Steel rods are priced per ton.');
    expect(mark.tagName).toBe('MARK');
    expect(mark).toHaveClass('bg-highlight');

    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    const rules = parseRules(css);
    const tokens = customProperties(rules, (selector) => selector.includes(':root'));
    const themeTokens = customProperties(rules, (selector) => selector.includes('@theme inline'));
    expect(tokens.get('--highlight')).toBe('#fff3a3');
    expect(themeTokens.get('--color-highlight')).toBe('var(--highlight)');
  });
});
