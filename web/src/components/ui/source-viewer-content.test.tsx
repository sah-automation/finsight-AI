import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { SourceViewerContent } from '@/components/ui/source-viewer-content';
import type { SourceViewerResponse } from '@/lib/api/events';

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
