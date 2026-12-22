import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { SourceViewerContent } from '@/components/ui/source-viewer-content';
import type { SourceViewerResponse } from '@/lib/api/events';
import { applyResolvedRule } from '../../../test/support/css';
import { findRepoRoot } from '../../../test/support/files';

const FLAT_TABLE_TEXT = [
  'Management discussion and analysis',
  'Overview',
  'Total net revenue increased 6.4% to $416,161 million in fiscal 2025.',
  'Key ratios',
  'Ratio FY2025 FY2024 FY2023',
  'Gross margin (%) 46.9% 46.2% 44.1%',
  'Operating margin (%) 32.0% 31.5% 29.8%',
  'Net margin (%) 26.9% 24.0% 25.3%',
  'Effective tax rate (%) 15.6% 24.1% 14.7%',
  'Margins are calculated on total net revenue.',
].join('\n');

function response(overrides: Partial<SourceViewerResponse> = {}): SourceViewerResponse {
  return {
    status: 'available',
    text: FLAT_TABLE_TEXT,
    content_type: 'text',
    ...overrides,
  };
}

describe('SourceViewerContent flat text rendering', () => {
  it('renders an embedded table as a real table instead of a text blob', () => {
    render(<SourceViewerContent data={response()} />);

    const table = screen.getByRole('table');
    expect(table).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'FY2025' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Gross margin (%)' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '46.9%' })).toBeInTheDocument();
    expect(table.closest('.fig')).not.toBeNull();
  });

  it('renders the label above the table as the table title', () => {
    render(<SourceViewerContent data={response()} />);
    expect(screen.getByRole('heading', { name: 'Key ratios' })).toBeInTheDocument();
  });

  it('keeps prose outside the table as context paragraphs', () => {
    render(<SourceViewerContent data={response()} />);
    expect(screen.getByText('Overview')).toBeInTheDocument();
    expect(
      screen.getByText('Total net revenue increased 6.4% to $416,161 million in fiscal 2025.'),
    ).toBeInTheDocument();
  });

  it('highlights the cited row when the highlight offset lands on it', () => {
    const rowStart = FLAT_TABLE_TEXT.indexOf('Gross margin (%)');
    render(
      <SourceViewerContent
        data={response({ highlight: { start_char: rowStart, end_char: rowStart + 5 } })}
      />,
    );

    const highlighted = document.querySelector('tr.hl');
    expect(highlighted).not.toBeNull();
    expect(highlighted?.textContent).toContain('Gross margin (%)');
  });

  it('wraps a cited span in mark for text-only sources', () => {
    const text = 'Total net revenue grew to $416,161 million in fiscal 2025.';
    render(
      <SourceViewerContent
        data={response({ text, highlight: { start_char: 0, end_char: 5 } })}
      />,
    );
    expect(screen.getByText('Total').tagName).toBe('MARK');
  });

  it('renders a structured table response with title, units and highlighted row', () => {
    const tableText = 'Ratio FY2025 FY2024\nGross margin 46.9% 46.2%\nNet margin 26.9% 24.0%';
    const rowStart = tableText.indexOf('Gross margin');
    render(
      <SourceViewerContent
        data={response({
          content_type: 'table',
          text: tableText,
          highlight: { start_char: rowStart, end_char: rowStart + 5 },
          table: {
            table_id: '4',
            context: 'Margins improved in absolute terms.',
            unit: 'Percent of revenue',
            headers: ['Ratio', 'FY2025', 'FY2024'],
            rows: [
              ['Gross margin', '46.9%', '46.2%'],
              ['Net margin', '26.9%', '24.0%'],
            ],
          },
          tables: [],
        })}
      />,
    );

    expect(screen.getByText('Margins improved in absolute terms.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Table 4' })).toBeInTheDocument();
    expect(screen.getByText('Percent of revenue')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Gross margin' }).closest('tr')).toHaveClass('hl');
  });
});

/** Shape returned by the live source-viewer API for a chunk citation. */
function nestedTable(
  tableId: string,
  headers: string[],
  rows: string[][],
): Record<string, unknown> {
  const payload = { headers, rows, page: 1 };
  return {
    table_id: tableId,
    id: tableId,
    payload,
    data: payload,
    structured: payload,
    json: payload,
    html: '<table></table>',
    needs_review: false,
    page: 1,
    page_number: 1,
    index: 0,
  };
}

function nestedResponse(
  text: string,
  table: Record<string, unknown>,
  highlight?: SourceViewerResponse['highlight'],
): SourceViewerResponse {
  return response({
    status: 'available',
    content_type: 'text',
    text,
    highlight,
    table: table as SourceViewerResponse['table'],
    tables: [table] as SourceViewerResponse['tables'],
  });
}

describe('SourceViewerContent live chunk citations', () => {
  it('renders the nested table payload as a table instead of flat headings', () => {
    const text = [
      'INVOICE',
      'From: SteelWorks Ltd, 45 Industrial Road, Chicago, IL',
      'To: Test Company',
      'Invoice No: INV-2026-0912',
      'Description',
      'Qty',
      'Unit price',
      'Amount',
      'Steel sheets 2mm',
      '100',
      '450.00',
      '45,000.00',
      'Total (USD): 70,500.00',
    ].join('\n');
    const table = nestedTable(
      'table-1',
      ['Description', 'Qty', 'Unit price', 'Amount'],
      [
        ['Steel sheets 2mm', '100', '450.00', '45,000.00'],
        ['', '', 'Total (USD):', '70,500.00'],
      ],
    );

    render(<SourceViewerContent data={nestedResponse(text, table)} />);

    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Qty' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Steel sheets 2mm' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '70,500.00' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Qty' })).toBeNull();
  });

  it('does not derive a two-column table from prose when a structured table exists', () => {
    const text = [
      'Test Company',
      'Income Statement, Fiscal Year 2026',
      'Line item Q1 2026 Q2 2026 Q3 2026 Q4 2026 FY 2026',
      'Revenue 1,200,000 1,350,000 1,280,000 1,500,000 5,330,000',
      'Gross profit 480,000 567,000 460,800 630,000 2,137,800',
    ].join('\n');
    const table = nestedTable(
      'table-1',
      ['Line item', 'Q1 2026', 'Q2 2026', 'Q3 2026', 'Q4 2026', 'FY 2026'],
      [
        ['Revenue', '1,200,000', '1,350,000', '1,280,000', '1,500,000', '5,330,000'],
        ['Gross profit', '480,000', '567,000', '460,800', '630,000', '2,137,800'],
      ],
    );

    render(<SourceViewerContent data={nestedResponse(text, table)} />);

    const tables = screen.getAllByRole('table');
    expect(tables).toHaveLength(1);
    expect(screen.getAllByRole('columnheader')).toHaveLength(6);
    expect(screen.getByRole('columnheader', { name: 'FY 2026' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '1,200,000' })).toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'FY' })).toBeNull();
  });

  it('does not repeat tab-delimited xlsx text when a structured table exists', () => {
    const text = [
      'Sheet: Budget vs Actual',
      'Test Company - Budget vs Actual FY2026 (USD)',
      'Line item\tQuarter\tBudget\tActual\tVariance\tVariance %',
      'Revenue\tQ1 2026\t1250000\t1200000\t-50000\t-0.04',
      'Revenue\tQ2 2026\t1300000\t1350000\t50000\t0.0384615384615385',
      'Note: Budget and Actual are fictional test data. Blue = typed inputs, black = formulas.',
    ].join('\n');
    const payload = {
      headers: ['Line item', 'Quarter', 'Budget', 'Actual', 'Variance', 'Variance %'],
      rows: [
        ['Revenue', 'Q1 2026', 1250000, 1200000, -50000, -0.04],
        ['Revenue', 'Q2 2026', 1300000, 1350000, 50000, 0.0384615384615385],
        ['Note: Budget and Actual are fictional test data. Blue = typed inputs, black = formulas.'],
      ],
      metadata: { name: 'Budget vs Actual', sheet: 'Budget vs Actual' },
      table_id: 'Budget vs Actual',
      page: 1,
    };
    const table = {
      table_id: 'Budget vs Actual',
      id: 'Budget vs Actual',
      payload,
      data: payload,
      structured: payload,
      json: payload,
      html: '<table></table>',
      needs_review: false,
      page: 1,
      page_number: 1,
      index: 0,
    };

    render(<SourceViewerContent data={nestedResponse(text, table)} />);

    expect(screen.getAllByRole('table')).toHaveLength(1);
    expect(screen.getByRole('columnheader', { name: 'Variance %' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '1250000' })).toBeInTheDocument();
    expect(screen.queryByText('Line item\tQuarter\tBudget\tActual\tVariance\tVariance %')).toBeNull();
    // table name should be human-friendly, not "Table Budget vs Actual"
    expect(screen.queryByRole('heading', { name: 'Table Budget vs Actual' })).toBeNull();
    expect(screen.getByRole('heading', { name: 'Budget vs Actual' })).toBeInTheDocument();
  });

  it('renders csv/docx style flat text into readable blocks', () => {
    const text = [
      'Quarterly Business Review',
      'Prepared by Finance Team',
      '',
      'Revenue grew 12% quarter over quarter.',
      'Operating expenses remained stable.',
    ].join('\n');
    render(<SourceViewerContent data={response({ text, content_type: 'text' })} />);

    expect(screen.getByRole('heading', { name: 'Quarterly Business Review' })).toBeInTheDocument();
    expect(screen.getByText(/Revenue grew 12% quarter over quarter/)).toBeInTheDocument();
  });
});

describe('SourceViewerContent highlighted-row styling', () => {
  it('paints every cited table cell with the global highlight rule, not just the hl class', () => {
    const text = 'Gross margin 46.9% 46.2%\nNet margin 26.9% 24.0%';
    const rowStart = text.indexOf('Gross margin');
    render(
      <SourceViewerContent
        data={nestedResponse(
          text,
          nestedTable('4', ['Ratio', 'FY2025', 'FY2024'], [
            ['Gross margin', '46.9%', '46.2%'],
            ['Net margin', '26.9%', '24.0%'],
          ]),
          { start_char: rowStart, end_char: rowStart + 5 },
        )}
      />,
    );

    const citedRow = screen.getByRole('cell', { name: 'Gross margin' }).closest('tr');
    expect(citedRow).toHaveClass('hl');
    expect(citedRow?.closest('.fig')).not.toBeNull();
    const citedCells = Array.from(citedRow?.querySelectorAll('td') ?? []);
    expect(citedCells).toHaveLength(3);

    // jsdom loads no global CSS and does not resolve var() in getComputedStyle,
    // so apply the stylesheet's real rule with its token resolved.
    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    const restore = applyResolvedRule(css, '.fig tr.hl td');
    expect(restore, 'globals.css must style .fig tr.hl td').toBeTypeOf('function');
    try {
      for (const cell of citedCells) {
        expect(getComputedStyle(cell).backgroundColor).toBe('rgb(255, 243, 163)');
        expect(getComputedStyle(cell).fontWeight).toBe('500');
      }
      expect(getComputedStyle(screen.getByRole('cell', { name: 'Net margin' })).backgroundColor).toBe('rgba(0, 0, 0, 0)');
    } finally {
      restore?.();
    }
  });
});

describe('SourceViewerContent rendering correctness', () => {
  it('renders null and undefined cells empty, never as literal text', () => {
    const table = nestedTable('budget', ['Line item', 'Q1', 'Q2'], [
      ['Revenue', null, undefined] as unknown as string[],
    ]);

    render(<SourceViewerContent data={nestedResponse('', table)} />);

    const row = screen.getByRole('cell', { name: 'Revenue' }).closest('tr');
    const cells = Array.from(row?.querySelectorAll('td') ?? []);
    expect(cells.map((cell) => cell.textContent)).toEqual(['Revenue', '', '']);
    expect(screen.queryByText('null')).toBeNull();
    expect(screen.queryByText('undefined')).toBeNull();
  });

  it('spans a one-cell note row across all header columns', () => {
    const table = nestedTable('budget', ['Line item', 'Budget', 'Actual'], [
      ['Revenue', '1250000', '1200000'],
      ['Note: figures are in USD.'],
    ]);

    render(<SourceViewerContent data={nestedResponse('', table)} />);

    const noteCell = screen.getByRole('cell', { name: 'Note: figures are in USD.' });
    expect(noteCell).toHaveAttribute('colspan', '3');
    expect(noteCell.closest('tr')?.querySelectorAll('td')).toHaveLength(1);
  });

  it('falls back to the widest row when a one-cell row has no headers', () => {
    const table = nestedTable('notes', [], [
      ['Revenue', '100', '200'],
      ['Note: unaudited.'],
    ]);

    render(<SourceViewerContent data={nestedResponse('', table)} />);

    expect(screen.getByRole('cell', { name: 'Note: unaudited.' })).toHaveAttribute('colspan', '3');
  });

  it('aligns numeric-looking cells with num/tabular styling without changing their values', () => {
    const table = nestedTable('4', ['Ratio', 'FY2025', 'FY2024'], [
      ['Gross margin', '46.9%', '-1,234.50'],
      ['Currency', '$416,161', '(2,500)'],
      ['Q1 2026', '100', '+4.6%'],
    ]);

    render(<SourceViewerContent data={nestedResponse('', table)} />);

    const numericValues = ['46.9%', '-1,234.50', '$416,161', '(2,500)', '100', '+4.6%'];
    const numericCells = numericValues.map((value) => screen.getByRole('cell', { name: value }));
    const labelCell = screen.getByRole('cell', { name: 'Gross margin' });
    const periodCell = screen.getByRole('cell', { name: 'Q1 2026' });

    expect(labelCell).not.toHaveClass('num');
    expect(periodCell).not.toHaveClass('num');
    for (const cell of numericCells) {
      expect(cell).toHaveClass('num');
    }

    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    const restoreAlign = applyResolvedRule(css, '.fig td.num');
    const restoreTabular = applyResolvedRule(css, '.num');
    expect(restoreAlign, 'globals.css must right-align numeric table cells').toBeTypeOf('function');
    expect(restoreTabular, 'globals.css must set tabular numbers').toBeTypeOf('function');
    try {
      for (const cell of numericCells) {
        expect(getComputedStyle(cell).textAlign).toBe('right');
        expect(getComputedStyle(cell).fontVariantNumeric).toBe('tabular-nums');
      }
      expect(getComputedStyle(labelCell).textAlign).not.toBe('right');
      expect(getComputedStyle(periodCell).textAlign).not.toBe('right');
    } finally {
      restoreAlign?.();
      restoreTabular?.();
    }
  });

  it('preserves citation highlighting in heading blocks', () => {
    const text = 'Overview\nRevenue grew 12% quarter over quarter.';
    render(
      <SourceViewerContent
        data={response({ text, highlight: { start_char: 0, end_char: 8 } })}
      />,
    );

    const heading = screen.getByRole('heading', { name: 'Overview' });
    expect(heading.querySelector('mark')?.textContent).toBe('Overview');
  });

  it('preserves citation highlighting in prose heading lines beside structured tables', () => {
    const text = 'Overview\nDescription | Amount\nSteel sheets | 45,000.00';
    const table = nestedTable('table-1', ['Description', 'Amount'], [
      ['Steel sheets', '45,000.00'],
    ]);

    render(
      <SourceViewerContent
        data={nestedResponse(text, table, { start_char: 0, end_char: 8 })}
      />,
    );

    const heading = screen.getByRole('heading', { name: 'Overview' });
    expect(heading.querySelector('mark')?.textContent).toBe('Overview');
  });

  it('does not promote plain numbers to headings', () => {
    render(
      <SourceViewerContent
        data={response({ text: '100\n\nRevenue grew 12%.', highlight: { start_char: 0, end_char: 3 } })}
      />,
    );

    expect(screen.queryByRole('heading', { name: '100' })).toBeNull();
    expect(screen.getByText('100').tagName).toBe('MARK');
    expect(screen.getByText('100').closest('p')).not.toBeNull();
  });

  it('exposes a highlighted table row as a mark, tr.hl scroll target when no mark exists', () => {
    const text = 'Description | Amount\nSteel sheets | 45,000.00\nTotal | 70,500.00';
    const start = text.indexOf('Steel sheets');
    const table = nestedTable('table-1', ['Description', 'Amount'], [
      ['Steel sheets', '45,000.00'],
      ['Total', '70,500.00'],
    ]);
    const { container } = render(
      <SourceViewerContent
        data={nestedResponse(text, table, { start_char: start, end_char: start + 12 })}
      />,
    );

    expect(container.querySelector('mark')).toBeNull();
    const target = container.querySelector('mark, tr.hl');
    expect(target?.tagName).toBe('TR');
    expect(target).toHaveClass('hl');
    expect(target?.textContent).toContain('Steel sheets');
  });
});
