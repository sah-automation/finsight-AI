import { describe, expect, it } from 'vitest';

import { parseSourceText, type SourceTextBlock } from '@/components/ui/source-text-blocks';

const PROD_TEXT = [
  'Management discussion and analysis',
  'Overview',
  'Total net revenue increased 6.4% to $416,161 million in fiscal 2025, from $391,035 million in fiscal 2024. Cost of',
  'revenue rose 5.0% to $220,960 million, so gross profit grew 8.0% to $195,201 million.',
  'Key ratios',
  'Ratio FY2025 FY2024 FY2023',
  'Gross margin (%) 46.9% 46.2% 44.1%',
  'Operating margin (%) 32.0% 31.5% 29.8%',
  'Net margin (%) 26.9% 24.0% 25.3%',
  'Effective tax rate (%) 15.6% 24.1% 14.7%',
  'Margins are calculated on total net revenue.',
  'Company A, Inc. - Form 10-K - fiscal year ended September 27, 2025 Page 3',
].join('\n');

function tables(blocks: SourceTextBlock[]): Extract<SourceTextBlock, { type: 'table' }>[] {
  return blocks.filter((block): block is Extract<SourceTextBlock, { type: 'table' }> => block.type === 'table');
}

describe('parseSourceText', () => {
  it('returns no blocks for empty text', () => {
    expect(parseSourceText('')).toEqual([]);
    expect(parseSourceText('   \n\n ')).toEqual([]);
  });

  it('keeps prose as paragraph blocks with original offsets', () => {
    const blocks = parseSourceText('Total net revenue grew.\nGross profit grew too.');
    expect(blocks).toHaveLength(1);
    expect(blocks[0]).toMatchObject({
      type: 'paragraph',
      text: 'Total net revenue grew.\nGross profit grew too.',
      start: 0,
      end: 'Total net revenue grew.\nGross profit grew too.'.length,
    });
  });

  it('promotes short standalone labels to heading blocks', () => {
    const blocks = parseSourceText('Overview\nRevenue grew in the quarter.');
    expect(blocks[0]).toMatchObject({ type: 'heading', text: 'Overview' });
    expect(blocks[1]).toMatchObject({ type: 'paragraph', text: 'Revenue grew in the quarter.' });
  });

  it('parses a whitespace-aligned table with a title, headers and rows', () => {
    const blocks = parseSourceText(PROD_TEXT);
    const found = tables(blocks);

    expect(found).toHaveLength(1);
    expect(found[0]).toMatchObject({
      title: 'Key ratios',
      headers: ['Ratio', 'FY2025', 'FY2024', 'FY2023'],
    });
    expect(found[0]!.rows).toEqual([
      ['Gross margin (%)', '46.9%', '46.2%', '44.1%'],
      ['Operating margin (%)', '32.0%', '31.5%', '29.8%'],
      ['Net margin (%)', '26.9%', '24.0%', '25.3%'],
      ['Effective tax rate (%)', '15.6%', '24.1%', '14.7%'],
    ]);
  });

  it('does not treat the prose lines with numbers as table rows', () => {
    const blocks = parseSourceText(PROD_TEXT);
    const prose = blocks.filter((block) => block.type === 'paragraph');
    expect(prose.some((block) => block.text.includes('Total net revenue increased'))).toBe(true);
    expect(prose.some((block) => block.text.includes('Margins are calculated'))).toBe(true);
  });

  it('does not treat a footer with a single trailing number as a table', () => {
    const blocks = parseSourceText('Company A, Inc. - Form 10-K - fiscal year ended 2025 Page 3');
    expect(tables(blocks)).toHaveLength(0);
  });

  it('parses pipe-delimited table rows', () => {
    const blocks = parseSourceText('Line item | Q1 2026 | Q2 2026\nRevenue | 1,200,000 | 1,350,000\nNet income | 127,500 | 185,250');
    const found = tables(blocks);
    expect(found).toHaveLength(1);
    expect(found[0]!.headers).toEqual(['Line item', 'Q1 2026', 'Q2 2026']);
    expect(found[0]!.rows).toEqual([
      ['Revenue', '1,200,000', '1,350,000'],
      ['Net income', '127,500', '185,250'],
    ]);
  });

  it('records row offsets so highlight can target a row', () => {
    const blocks = parseSourceText(PROD_TEXT);
    const table = tables(blocks)[0]!;
    expect(table.rowRanges).toHaveLength(4);
    expect(table.rowRanges[0]!.start).toBeGreaterThan(0);
    expect(table.rowRanges[0]!.end).toBeGreaterThan(table.rowRanges[0]!.start);
  });

  it('keeps a single table row as a paragraph (needs a header plus one row)', () => {
    const blocks = parseSourceText('Ratio FY2025\nGross margin 46.9%');
    expect(tables(blocks)).toHaveLength(0);
  });
});
