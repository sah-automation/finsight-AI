/**
 * Convert a source-viewer text blob into renderable blocks.
 *
 * The source-viewer API sometimes returns a text chunk whose visible text
 * contains a whitespace-aligned (or pipe-delimited) table. `UI_STANDARDS.md`
 * §7.3 and the Phase 1 plan require tables to stay tables, so this module
 * detects those runs and exposes them as structured blocks while leaving the
 * surrounding prose intact. It is a pure function with no client-side state.
 */

export interface SourceTextOffsetRange {
  start: number;
  end: number;
}

export interface SourceTextParagraphBlock extends SourceTextOffsetRange {
  type: 'paragraph';
  text: string;
}

export interface SourceTextHeadingBlock extends SourceTextOffsetRange {
  type: 'heading';
  text: string;
}

export interface SourceTextTableBlock extends SourceTextOffsetRange {
  type: 'table';
  title?: string;
  headers: string[];
  rows: string[][];
  /** Character offsets of each data row in the original text. */
  rowRanges: SourceTextOffsetRange[];
}

export type SourceTextBlock =
  | SourceTextParagraphBlock
  | SourceTextHeadingBlock
  | SourceTextTableBlock;

interface LineRecord {
  text: string;
  trimmed: string;
  start: number;
  end: number;
}

interface TableRowCandidate {
  cells: string[];
  line: LineRecord;
}

const VALUE_TOKEN = /^(?:[$€£]?\d[\d,]*(?:\.\d+)?%?|\(?-?\d[\d,]*(?:\.\d+)?\)?%?|FY\d{4}|Q[1-4]\s*\d{4})$/;

function recordLines(text: string): LineRecord[] {
  const lines: LineRecord[] = [];
  let offset = 0;
  for (const line of text.split('\n')) {
    lines.push({
      text: line,
      trimmed: line.trim(),
      start: offset,
      end: offset + line.length,
    });
    offset += line.length + 1;
  }
  return lines;
}

function parsePipeRow(line: LineRecord): TableRowCandidate | null {
  if (!line.trimmed.includes('|')) return null;
  const cells = line.trimmed.split('|').map((cell) => cell.trim());
  if (cells.length < 2 || cells.some((cell) => cell === '')) return null;
  return { cells, line };
}

function parseDelimitedRow(line: LineRecord, delimiter: string): TableRowCandidate | null {
  if (!line.trimmed.includes(delimiter)) return null;
  const cells = line.text.split(delimiter).map((cell) => cell.trim());
  if (cells.length < 2) return null;
  if (cells.every((cell) => cell === '')) return null;
  return { cells, line };
}

function detectDelimiter(lines: LineRecord[], start: number): string | null {
  const sample = lines.slice(start, start + 6).filter((l) => l.trimmed.length > 0);
  if (sample.length < 2) return null;
  for (const delimiter of ['\t', ';', ',']) {
    const counts = sample
      .map((l) => (l.text.match(new RegExp(delimiter === '\t' ? '\\t' : `\\${delimiter}`, 'g')) || []).length)
      .filter((n) => n > 0);
    if (counts.length >= 2) {
      const min = Math.min(...counts);
      const max = Math.max(...counts);
      if (min >= 1 && max - min <= 2) return delimiter;
    }
  }
  return null;
}

function parseAlignedRow(line: LineRecord, columnCount: number): TableRowCandidate | null {
  const tokens = line.trimmed.split(/\s+/).filter(Boolean);
  if (tokens.length < columnCount + 1) return null;

  const valueTokens = tokens.slice(-columnCount);
  if (!valueTokens.every((token) => VALUE_TOKEN.test(token))) return null;

  const label = tokens.slice(0, tokens.length - columnCount).join(' ');
  if (!label) return null;
  return { cells: [label, ...valueTokens], line };
}

function looksLikeHeading(line: LineRecord): boolean {
  const value = line.trimmed;
  if (!value || value.length > 80) return false;
  if (/[.!?,;:]$/.test(value)) return false;
  if (value.includes('|') || value.includes('\t')) return false;
  // Avoid turning data-like lines into headings.
  if (/^\d[\d,./-]*$/.test(value)) return false;
  if (/^[$€£]?\d/.test(value)) return false;
  // A heading is a short standalone label, not a sentence.
  return value.split(/\s+/).length <= 8;
}

function columnCountFromHeader(line: LineRecord): number | null {
  const pipe = parsePipeRow(line);
  if (pipe) return pipe.cells.length;

  const tokens = line.trimmed.split(/\s+/).filter(Boolean);
  for (let count = tokens.length - 1; count >= 1; count -= 1) {
    const values = tokens.slice(-count);
    if (values.every((token) => VALUE_TOKEN.test(token))) return count;
  }
  return null;
}

function isTableHeader(line: LineRecord): boolean {
  return columnCountFromHeader(line) !== null;
}

/**
 * Split flat source text into paragraphs, headings and tables.
 *
 * A table is a run of at least two consecutive non-blank lines with the same
 * number of value columns. The first line is the header, the rest are rows.
 * A short label directly above the run becomes the table title.
 */
export function parseSourceText(text: string): SourceTextBlock[] {
  if (!text.trim()) return [];

  const lines = recordLines(text);
  const blocks: SourceTextBlock[] = [];
  let paragraphLines: LineRecord[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    const first = paragraphLines[0]!;
    const last = paragraphLines[paragraphLines.length - 1]!;
    blocks.push({
      type: 'paragraph',
      text: text.slice(first.start, last.end),
      start: first.start,
      end: last.end,
    });
    paragraphLines = [];
  };

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]!;
    if (!line.trimmed) {
      flushParagraph();
      continue;
    }

    // Delimited tables (CSV/TSV-ish text extracted from xlsx/csv/docx)
    const delimiter = detectDelimiter(lines, index);
    if (delimiter) {
      const header = parseDelimitedRow(line, delimiter);
      const rows: TableRowCandidate[] = [];
      if (header) {
        for (let cursor = index + 1; cursor < lines.length; cursor += 1) {
          const candidate = lines[cursor]!;
          if (!candidate.trimmed) break;
          const row = parseDelimitedRow(candidate, delimiter);
          if (!row) break;
          rows.push(row);
        }
      }
      if (header && rows.length >= 2) {
        flushParagraph();
        let title: string | undefined;
        const previousBlock = blocks[blocks.length - 1];
        if (previousBlock?.type === 'heading') {
          title = previousBlock.text;
          blocks.pop();
        }
        const lastRow = rows[rows.length - 1]!;
        blocks.push({
          type: 'table',
          title,
          headers: header.cells,
          rows: rows.map((row) => row.cells),
          rowRanges: rows.map((row) => ({ start: row.line.start, end: row.line.end })),
          start: line.start,
          end: lastRow.line.end,
        });
        index += rows.length;
        continue;
      }
    }

    const headerColumns = columnCountFromHeader(line);
    if (headerColumns === null || !isTableHeader(line)) {
      if (looksLikeHeading(line)) {
        flushParagraph();
        blocks.push({
          type: 'heading',
          text: line.trimmed,
          start: line.start + (line.text.indexOf(line.trimmed) >= 0 ? line.text.indexOf(line.trimmed) : 0),
          end: line.start + line.text.indexOf(line.trimmed) + line.trimmed.length,
        });
        continue;
      }
      paragraphLines.push(line);
      continue;
    }

    const rows: TableRowCandidate[] = [];
    for (let cursor = index + 1; cursor < lines.length; cursor += 1) {
      const candidate = lines[cursor]!;
      if (!candidate.trimmed) break;
      const pipe = parsePipeRow(candidate);
      const aligned = pipe ?? parseAlignedRow(candidate, headerColumns);
      if (!aligned) break;
      if (aligned.cells.length !== headerColumns + (pipe ? 0 : 1)) break;
      rows.push(aligned);
    }

    // Fewer than two data rows is more likely prose than a real table.
    // Keep the lines intact rather than risk flattening a sentence pair.
    if (rows.length < 2) {
      paragraphLines.push(line);
      continue;
    }

    flushParagraph();

    const header = parsePipeRow(line) ?? parseAlignedRow(line, headerColumns);
    const headers = header?.cells ?? [];

    // Consume a short label directly above the table as its title.
    let title: string | undefined;
    const previousBlock = blocks[blocks.length - 1];
    if (previousBlock?.type === 'heading') {
      title = previousBlock.text;
      blocks.pop();
    }

    const lastRow = rows[rows.length - 1]!;
    blocks.push({
      type: 'table',
      title,
      headers,
      rows: rows.map((row) => row.cells),
      rowRanges: rows.map((row) => ({ start: row.line.start, end: row.line.end })),
      start: line.start,
      end: lastRow.line.end,
    });

    index += rows.length;
  }

  flushParagraph();
  return blocks;
}
