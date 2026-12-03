/**
 * Browser-side chart export for `/charts`.
 *
 * Binding rules (ADR-0010 §24–25, ADR-0014 §34, phase2_spec §298):
 *  - One API response feeds rendering AND export; this module lays out only
 *    strings/rows handed to it — it never computes a figure.
 *  - Filenames are opaque: `chart-{chartId}-{companySlug}-{UTC-date}.{png,pdf}`,
 *      no company name or readable identifier.
 *  - Export content carries company name, opaque id, period range, currency,
 *      units, source list and a UTC `generated_at`.
 *  - No server renderer, no export endpoint, no npm dependency. The prototype's
 *      `window.print()` PDF and title-based filename are illustrations, not
 *      acceptance.
 */

export interface ChartExportSource {
  title: string;
  version: string;
}

export interface ChartExportMeta {
  chartId: string;
  companySlug: string;
  companyName: string;
  generatedAt: string;
  periodRange: string;
  currency: string;
  units: string;
  sources: readonly ChartExportSource[];
}

export interface ChartExportSheet {
  title: string;
  subtitle: string;
  summary: string;
  meta: ChartExportMeta;
  tableHead: readonly string[];
  rows: readonly (readonly string[])[];
}

/** `chart-{chartId}-{companySlug}-{YYYY-MM-DD}.{ext}` — UTC date of `generatedAt`. */
export function chartExportFilename(meta: ChartExportMeta, ext: 'png' | 'pdf'): string {
  const day = new Date(meta.generatedAt).toISOString().slice(0, 10);
  return `chart-${meta.chartId}-${meta.companySlug}-${day}.${ext}`;
}

/** Plain-text metadata block printed in both PNG and PDF exports. */
export function exportSheetLines(sheet: ChartExportSheet): string[] {
  const { title, subtitle, summary, meta } = sheet;
  const generated = new Date(meta.generatedAt).toISOString();
  const lines: string[] = [
    title,
    subtitle,
    '',
    summary,
    '',
    `Company: ${meta.companyName}`,
    `Company ID: ${meta.companySlug}`,
    `Period: ${meta.periodRange}`,
    `Currency: ${meta.currency}`,
    `Units: ${meta.units}`,
    `Generated: ${generated}Z`,
    '',
    'Sources:',
    ...meta.sources.map((s) => `  - ${s.title}, ${s.version}`),
  ];
  return lines;
}

/** Escape a string for a PDF literal string (escape ( ) \). */
function pdfString(value: string): string {
  let out = '';
  for (let i = 0; i < value.length; i++) {
    const ch = value.charAt(i);
    if (ch === '(' || ch === ')' || ch === '\\') {
      out += '\\' + ch;
    } else if (ch === '−') {
      out += '-'; // U+2212 minus is not in WinAnsi/Helvetica
    } else if (ch === '’' || ch === '‘') {
      out += "'";
    } else if (ch === '“' || ch === '”') {
      out += '"';
    } else if (ch === '–' || ch === '—') {
      out += '-';
    } else if (ch.charCodeAt(0) < 0x20 || ch.charCodeAt(0) > 0x7e) {
      out += '?';
    } else {
      out += ch;
    }
  }
  return out;
}

const ascii = (s: string): Uint8Array => new TextEncoder().encode(s);

/** Read a canvas colour from a CSS custom property (the app's tokens), with a
   named-color fallback so nothing is hand-copied as a hex/rgb literal. */
function canvasColor(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback;
  return getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim() || fallback;
}

const CANVAS_BG = canvasColor('--bg-surface', 'white');
const CANVAS_INK = canvasColor('--text-primary', 'black');
const CANVAS_MUTED = canvasColor('--text-muted', 'gray');

function concatBytes(chunks: Uint8Array[]): Uint8Array {
  let total = 0;
  for (const c of chunks) total += c.byteLength;
  const out = new Uint8Array(total);
  let pos = 0;
  for (const c of chunks) {
    out.set(c, pos);
    pos += c.byteLength;
  }
  return out;
}

/**
 * Build a single-page PDF 1.4 embedding a JPEG plus metadata text.
 *
 * Objects:
 *  1 Catalog -> Pages 2
 *  2 Pages   -> Kids [3] /MediaBox
 *  3 Page    -> /Contents 5, /Resources (Font 4, XObject 6)
 *  4 Font    -> Helvetica
 *  5 Contents stream -> text lines below the image
 *  6 Image stream    -> DCTDecode JPEG
 */
export function buildPdfDocument(input: {
  jpeg: Uint8Array;
  imageWidth: number;
  imageHeight: number;
  lines: readonly string[];
}): Uint8Array {
  const { jpeg, imageWidth, imageHeight, lines } = input;

  const lineHeight = 14;
  const textTop = 40;
  const pageW = imageWidth;
  const pageH = imageHeight + textTop + lines.length * lineHeight + 40;

  const chunks: Uint8Array[] = [];
  const objOffsets = new Map<number, number>();
  let offset = 0;

  function emit(bytes: Uint8Array): void {
    chunks.push(bytes);
    offset += bytes.byteLength;
  }

  function obj(num: number, content: Uint8Array): void {
    objOffsets.set(num, offset);
    emit(ascii(`${num} 0 obj\n`));
    emit(content);
    emit(ascii('\nendobj\n'));
  }

  emit(ascii('%PDF-1.4\n'));

  // Object 6: image stream (dict + raw JPEG stream).
  const imageDict =
    `<< /Type /XObject /Subtype /Image /Name /Im1 /Width ${imageWidth} /Height ${imageHeight} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpeg.byteLength} >>`;
  obj(
    6,
    concatBytes([
      ascii(imageDict),
      ascii('\nstream\n'),
      jpeg,
      ascii('\nendstream\n'),
    ]),
  );

  // Object 5: contents stream — text lines under the image.
  const textOps: string[] = [];
  let y = pageH - textTop;
  for (const line of lines) {
    textOps.push(`BT /F1 12 Tf 12 ${y} Td (${pdfString(line)}) Tj ET`);
    y -= lineHeight;
  }
  // Place the image under the text block.
  const imageBottom = y - 10;
  textOps.push(
    `q ${imageWidth} 0 0 ${imageHeight} 0 ${imageBottom} cm /Im1 Do Q`,
  );
  obj(5, ascii(textOps.join('\n') + '\n'));

  // Object 4: font.
  obj(4, ascii('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'));

  // Object 3: page.
  obj(
    3,
    ascii(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW} ${pageH}] ` +
        `/Resources << /Font << /F1 4 0 R >> /XObject << /Im1 6 0 R >> >> ` +
        `/Contents 5 0 R >>`,
    ),
  );

  // Object 2: pages.
  obj(2, ascii(`<< /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 ${pageW} ${pageH}] >>`));

  // Object 1: catalog.
  obj(1, ascii('<< /Type /Catalog /Pages 2 0 R >>'));

  // xref table.
  const maxObj = 6;
  const xrefOffset = offset;
  emit(ascii('xref\n'));
  emit(ascii(`0 ${maxObj + 1}\n`));
  emit(ascii('0000000000 65535 f \n'));
  for (let i = 1; i <= maxObj; i++) {
    const off = objOffsets.get(i)!;
    emit(ascii(`${off.toString().padStart(10, '0')} 00000 n \n`));
  }

  // trailer.
  emit(ascii('trailer\n'));
  emit(ascii(`<< /Size ${maxObj + 1} /Root 1 0 R >>\n`));
  emit(ascii('startxref\n'));
  emit(ascii(`${xrefOffset}\n`));
  emit(ascii('%%EOF\n'));

  return concatBytes(chunks);
}

/** Data-URL (base64 JPEG) -> Uint8Array. Returns null on failure. */
function dataUrlToBytes(dataUrl: string): Uint8Array | null {
  const comma = dataUrl.indexOf(',');
  if (comma === -1) return null;
  const base64 = dataUrl.slice(comma + 1);
  let bin: string;
  try {
    bin = atob(base64);
  } catch {
    return null;
  }
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

/** Inline CSS custom properties into serialized SVG so it rasterizes standalone. */
function inlineSvgVariables(svg: SVGSVGElement): string {
  const style = getComputedStyle(document.documentElement);
  return new XMLSerializer()
    .serializeToString(svg)
    .replace(/var\((--[\w-]+)\)/g, (_m, name: string) => {
      return style.getPropertyValue(name).trim() || 'black';
    });
}

/** 2x white-background PNG canvas with metadata text + optional chart SVG. */
export async function renderChartPng(
  sheet: ChartExportSheet,
  svg: SVGSVGElement | null,
): Promise<Blob> {
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('renderChartPng: canvas 2D context is unavailable');

  const lines = exportSheetLines(sheet);
  const scale = 2;
  const textTop = 24 * scale;
  const lineHeight = 16 * scale;
  const imageTop = textTop + lines.length * lineHeight + 24 * scale;
  let imageW = 0;
  let imageH = 0;

  if (svg) {
    const { width, height } = svg.viewBox.baseVal;
    imageW = width * scale;
    imageH = height * scale;
  }
  canvas.width = Math.max(500, imageW);
  canvas.height = imageTop + imageH + 24 * scale;

  ctx.fillStyle = CANVAS_BG;
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  ctx.fillStyle = CANVAS_INK;
  ctx.textBaseline = 'top';
  let y = textTop;
  ctx.font = `bold ${18 * scale}px Inter, Arial, sans-serif`;
  ctx.fillText(sheet.title, 12 * scale, y);
  y += lineHeight;
  ctx.font = `${13 * scale}px Inter, Arial, sans-serif`;
  ctx.fillStyle = CANVAS_MUTED;
  ctx.fillText(sheet.subtitle, 12 * scale, y);
  y += lineHeight * 2;

  ctx.fillStyle = CANVAS_INK;
  ctx.font = `bold ${13 * scale}px Inter, Arial, sans-serif`;
  ctx.fillText(sheet.summary, 12 * scale, y);
  y += lineHeight;
  ctx.font = `${12 * scale}px Inter, Arial, sans-serif`;
  ctx.fillStyle = CANVAS_MUTED;
  for (const line of lines.slice(3)) {
    ctx.fillText(line, 12 * scale, y);
    y += lineHeight;
  }

  if (svg && imageW > 0 && imageH > 0) {
    const svgXml = inlineSvgVariables(svg);
    const img = new Image();
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svgXml);
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error('renderChartPng: failed to rasterize SVG'));
    });
    ctx.drawImage(img, 0, imageTop, imageW, imageH);
  }

  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(new Error('renderChartPng: canvas toBlob failed'))),
      'image/png',
    );
  });
}

/** Rasterize chart + metadata to JPEG, then embed in a PDF document. */
export async function renderChartPdf(
  sheet: ChartExportSheet,
  svg: SVGSVGElement | null,
): Promise<Blob> {
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('renderChartPdf: canvas 2D context is unavailable');

  const lines = exportSheetLines(sheet);
  const scale = 2;
  const textTop = 24 * scale;
  const lineHeight = 16 * scale;
  const imageTop = textTop + lines.length * lineHeight + 24 * scale;
  let imageW = 0;
  let imageH = 0;

  if (svg) {
    const { width, height } = svg.viewBox.baseVal;
    imageW = width * scale;
    imageH = height * scale;
  }
  canvas.width = Math.max(500, imageW);
  canvas.height = imageTop + imageH + 24 * scale;

  ctx.fillStyle = CANVAS_BG;
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  ctx.fillStyle = CANVAS_INK;
  ctx.textBaseline = 'top';
  let y = textTop;
  ctx.font = `bold ${18 * scale}px Inter, Arial, sans-serif`;
  ctx.fillText(sheet.title, 12 * scale, y);
  y += lineHeight;
  ctx.font = `${13 * scale}px Inter, Arial, sans-serif`;
  ctx.fillStyle = CANVAS_MUTED;
  ctx.fillText(sheet.subtitle, 12 * scale, y);
  y += lineHeight * 2;

  ctx.fillStyle = CANVAS_INK;
  ctx.font = `bold ${13 * scale}px Inter, Arial, sans-serif`;
  ctx.fillText(sheet.summary, 12 * scale, y);
  y += lineHeight;
  ctx.font = `${12 * scale}px Inter, Arial, sans-serif`;
  ctx.fillStyle = CANVAS_MUTED;
  for (const line of lines.slice(3)) {
    ctx.fillText(line, 12 * scale, y);
    y += lineHeight;
  }

  if (svg && imageW > 0 && imageH > 0) {
    const svgXml = inlineSvgVariables(svg);
    const img = new Image();
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svgXml);
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error('renderChartPdf: failed to rasterize SVG'));
    });
    ctx.drawImage(img, 0, imageTop, imageW, imageH);
  }

  const dataUrl = canvas.toDataURL('image/jpeg', 0.92);
  const jpeg = dataUrlToBytes(dataUrl);
  if (!jpeg) {
    throw new Error('renderChartPdf: failed to encode JPEG');
  }

  const pdfBytes = buildPdfDocument({
    jpeg,
    imageWidth: canvas.width,
    imageHeight: canvas.height,
    lines,
  });
  return new Blob([pdfBytes as unknown as BlobPart], {
    type: 'application/pdf',
  });
}

/** Trigger a browser download with the opaque filename. Safe to import in Node. */
export function downloadBlob(blob: Blob, filename: string): void {
  if (typeof document === 'undefined' || typeof URL === 'undefined') {
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
