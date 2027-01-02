import { api, API_BASE_PATH } from '@/lib/api/client';
import type { components, paths } from '@/generated/api';

/** Source-viewer v1 contract types mirror the published OpenAPI schema. */
export type SourceViewerHighlight = components['schemas']['SourceViewerHighlight'];
export type SourceViewerTable = components['schemas']['SourceViewerTable'];
export type SourceViewerParagraphBlock = components['schemas']['SourceViewerParagraphBlock'];
export type SourceViewerTableBlockRef = components['schemas']['SourceViewerTableBlockRef'];
export type SourceViewerBlock = SourceViewerParagraphBlock | SourceViewerTableBlockRef;
export type SourceViewerResponse = components['schemas']['SourceViewerResponse'];
export type SourceViewerNotAvailableResponse = { status: 'not_available' };
export type SourceViewerClientResponse = SourceViewerResponse | SourceViewerNotAvailableResponse;
export type SourceViewerOriginalResponse = components['schemas']['SourceViewerOriginalResponse'];

export interface SourceViewerCitation {
  document_id: string;
  citation_id: string;
  document_title?: string;
  document_version?: string | number;
  page_number?: number | string;
  table_id?: string;
  category?: string | null;
  period?: string | null;
  document_status?: string | null;
}

export type SourceViewerErrorKind = 'busy' | 'unavailable';

/** 429 (busy) and 503 (unavailable) get distinct user-facing messages and retry. */
export class ApiSourceViewerError extends Error {
  constructor(public readonly kind: SourceViewerErrorKind) {
    super(kind === 'busy' ? 'Service busy' : 'Service unavailable');
    this.name = 'ApiSourceViewerError';
  }
}

export interface AskStatusEvent {
  type: 'status';
  status: string;
}

export interface AskDeltaEvent {
  type: 'delta';
  text: string;
}

export interface AskCitationEvent {
  type: 'citation';
  citation: Record<string, unknown>;
}

export interface AskInsufficientDataEvent {
  type: 'insufficient_data';
  reason: string;
}

export interface AnswerTextBlock {
  block_type: 'text';
  text: string;
  citations?: Record<string, unknown>[];
}

export interface AnswerTableBlock {
  block_type: 'table';
  title: string;
  headers: string[];
  rows: string[][];
  units?: string | null;
  currency?: string | null;
  period?: string | null;
  highlighted_row?: number | null;
  citations?: Record<string, unknown>[];
  source_table_id?: string | null;
}

export interface ChartPayload {
  chart_id: string;
  spec: {
    chart_id?: string;
    chart_type?: string;
    kpi_codes?: string[];
    [key: string]: unknown;
  };
  series: Array<{
    label?: string;
    data?: Array<number | null>;
    points?: Array<{
      value?: number | null;
      period?: string;
      computation_status?: string;
      [key: string]: unknown;
    }>;
    [key: string]: unknown;
  }>;
  variance_rows?: Array<Record<string, unknown>>;
  export_metadata?: Record<string, unknown> | null;
  citations?: Record<string, unknown>[];
}

export interface AnswerChartBlock extends ChartPayload {
  block_type: 'chart';
}

export type AnswerBlock = AnswerTextBlock | AnswerTableBlock | AnswerChartBlock;

export interface AskTextBlockEvent {
  type: 'block:text';
  text: string;
  citations?: Record<string, unknown>[];
}

export interface AskTableBlockEvent {
  type: 'block:table';
  block: AnswerTableBlock;
}

export interface AskChartBlockEvent {
  type: 'block:chart';
  block: AnswerChartBlock;
}

export interface AskCompleteEvent {
  type: 'complete';
  threadId?: string;
  answerId?: string;
  cached?: boolean;
  insufficientData?: boolean;
  relatedQuestions?: string[];
  related?: string[];
  blocks_summary?: {
    count: number;
    types: string[];
  };
}

export type AskErrorCode =
  | 'busy'
  | 'permission_denied'
  | 'invalid_request'
  | 'temporarily_unavailable';

export interface AskErrorEvent {
  type: 'error';
  code: AskErrorCode;
}

export type AskEvent =
  | AskStatusEvent
  | AskDeltaEvent
  | AskCitationEvent
  | AskTextBlockEvent
  | AskTableBlockEvent
  | AskChartBlockEvent
  | AskInsufficientDataEvent
  | AskCompleteEvent
  | AskErrorEvent;

export class ApiSessionExpiredError extends Error {
  constructor() {
    super('Session expired');
    this.name = 'ApiSessionExpiredError';
  }
}

export class ApiUnavailableError extends Error {
  constructor() {
    super('Backend unavailable');
    this.name = 'ApiUnavailableError';
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function text(record: Record<string, unknown>, ...names: string[]): string | undefined {
  for (const name of names) {
    const value = record[name];
    if (typeof value === 'string' && value) {
      return value;
    }
  }
  return undefined;
}

function boolean(record: Record<string, unknown>, ...names: string[]): boolean | undefined {
  for (const name of names) {
    const value = record[name];
    if (typeof value === 'boolean') {
      return value;
    }
  }
  return undefined;
}

function errorCode(value: unknown): AskErrorCode {
  switch (value) {
    case 'BusyError':
      return 'busy';
    case 'AuthorizationError':
      return 'permission_denied';
    case 'ValidationError':
      return 'invalid_request';
    default:
      return 'temporarily_unavailable';
  }
}

function normalizeEvent(name: string, data: unknown): AskEvent | null {
  const record = isRecord(data) ? data : {};
  switch (name) {
    case 'status': {
      const status = text(record, 'status', 'state');
      return status ? { type: 'status', status } : null;
    }
    case 'delta': {
      const value = text(record, 'delta', 'text', 'content');
      return value ? { type: 'delta', text: value } : null;
    }
    case 'citation': {
      const citation = isRecord(record.citation) ? record.citation : record;
      return Object.keys(citation).length > 0 ? { type: 'citation', citation } : null;
    }
    case 'block:text': {
      const value = text(record, 'text');
      return value
        ? {
            type: 'block:text',
            text: value,
            citations: Array.isArray(record.citations)
              ? (record.citations as Record<string, unknown>[])
              : [],
          }
        : null;
    }
    case 'block:table': {
      if (record.block_type !== 'table') return null;
      return { type: 'block:table', block: record as unknown as AnswerTableBlock };
    }
    case 'block:chart': {
      if (record.block_type !== 'chart') return null;
      return { type: 'block:chart', block: record as unknown as AnswerChartBlock };
    }
    case 'insufficient_data':
      return {
        type: 'insufficient_data',
        reason: text(record, 'reason', 'message') ?? '',
      };
    case 'complete': {
      const summary = record.blocks_summary;
      const blocksSummary =
        isRecord(summary) &&
        typeof summary.count === 'number' &&
        Array.isArray(summary.types)
          ? {
              count: summary.count,
              types: summary.types.filter((item): item is string => typeof item === 'string'),
            }
          : undefined;
      return {
        type: 'complete',
        threadId: text(record, 'thread_id', 'threadId'),
        answerId: text(record, 'answer_id', 'answerId'),
        cached: boolean(record, 'cached'),
        insufficientData: boolean(record, 'insufficient_data', 'insufficientData'),
        relatedQuestions:
          Array.isArray(record.related_questions)
            ? record.related_questions.filter((item): item is string => typeof item === 'string')
            : Array.isArray(record.relatedQuestions)
              ? record.relatedQuestions.filter((item): item is string => typeof item === 'string')
              : undefined,
        related:
          Array.isArray(record.related)
            ? record.related.filter((item): item is string => typeof item === 'string')
            : undefined,
        ...(blocksSummary ? { blocks_summary: blocksSummary } : {}),
      };
    }
    case 'error':
      return { type: 'error', code: errorCode(record.code) };
    case 'busy':
      return { type: 'error', code: 'busy' };
    default:
      return null;
  }
}

/** Parses one SSE frame. Unknown or malformed frames are ignored. */
export function parseSseFrame(frame: string): AskEvent | null {
  let eventName = 'message';
  const dataLines: string[] = [];

  for (const line of frame.split('\n')) {
    if (!line || line.startsWith(':')) {
      continue;
    }
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }
    if (field === 'event') {
      eventName = value;
    } else if (field === 'data') {
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  let data: unknown;
  try {
    data = JSON.parse(dataLines.join('\n'));
  } catch {
    return null;
  }
  return normalizeEvent(eventName, data);
}

/** Reads a verified-sentence SSE stream and emits typed events. */
export async function readSseStream(
  stream: ReadableStream<Uint8Array>,
  onEvent: (event: AskEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const flushFrames = (): void => {
    buffer = buffer.replace(/\r\n/g, '\n');
    let index = buffer.indexOf('\n\n');
    while (index !== -1) {
      const frame = buffer.slice(0, index);
      buffer = buffer.slice(index + 2);
      const event = parseSseFrame(frame);
      if (event) {
        onEvent(event);
      }
      index = buffer.indexOf('\n\n');
    }
  };

  try {
    while (true) {
      if (signal?.aborted) {
        throw new DOMException('The stream was aborted.', 'AbortError');
      }
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      flushFrames();
    }
    buffer += decoder.decode();
    flushFrames();
    if (buffer.trim()) {
      const event = parseSseFrame(buffer);
      if (event) {
        onEvent(event);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export interface AskQuestionInput {
  question: string;
  threadId?: string | null;
  companyId?: string | null;
  role?: string | null;
  accessScope?: string[] | null;
  allowedCategories?: string[] | null;
}

export interface AskStreamOptions {
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
  onEvent: (event: AskEvent) => void;
}

// Type for the ask request body from generated types
type AskQuestionRequest = NonNullable<paths['/ask']['post']['requestBody']>['content']['application/json'];

/**
 * Stream a question to the /ask endpoint using SSE.
 * Uses fetch directly for SSE streaming since openapi-fetch doesn't support streaming responses.
 * The request body is typed from the generated OpenAPI schema.
 */
export async function streamAskQuestion(
  input: AskQuestionInput,
  options: AskStreamOptions,
): Promise<void> {
  const fetchImpl = options.fetchImpl ?? fetch;
  const response = await fetchImpl(`${API_BASE_PATH}/ask`, {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: {
      Accept: 'text/event-stream',
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      question: input.question,
      ...(input.threadId ? { thread_id: input.threadId } : {}),
      ...(input.companyId ? { company_id: input.companyId } : {}),
      ...(input.role ? { role: input.role } : {}),
      ...(() => {
        const scope = input.accessScope ?? input.allowedCategories ?? null;
        return scope !== undefined && scope !== null ? { access_scope: scope } : {};
      })(),
    } satisfies AskQuestionRequest),
    signal: options.signal,
  });

  if (response.status === 401) {
    throw new ApiSessionExpiredError();
  }
  const contentType = response.headers.get('content-type') ?? '';
  if (!response.ok || !response.body || !contentType.includes('text/event-stream')) {
    throw new ApiUnavailableError();
  }

  await readSseStream(response.body, options.onEvent, options.signal);
}

const CITATION_UNAVAILABLE_STATUSES = new Set([403, 404, 410]);
const SOURCE_VIEWER_TRANSIENT_STATUSES = new Set([429, 503]);
const SOURCE_VIEWER_MAX_ATTEMPTS = 3;
const SOURCE_VIEWER_RETRY_DELAY_MS = 250;

function sourceViewerErrorForStatus(status: number): ApiSourceViewerError | null {
  if (status === 429) return new ApiSourceViewerError('busy');
  if (status === 503) return new ApiSourceViewerError('unavailable');
  return null;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(new DOMException('The operation was aborted.', 'AbortError'));
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      reject(new DOMException('The operation was aborted.', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

async function fetchSourceViewerWithRetry(
  fetchImpl: typeof fetch,
  url: string,
  signal?: AbortSignal,
): Promise<Response> {
  let lastError: unknown;
  for (let attempt = 0; attempt < SOURCE_VIEWER_MAX_ATTEMPTS; attempt += 1) {
    try {
      const response = await fetchImpl(url, {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal,
      });
      if (!SOURCE_VIEWER_TRANSIENT_STATUSES.has(response.status) || attempt === SOURCE_VIEWER_MAX_ATTEMPTS - 1) {
        return response;
      }
    } catch (error) {
      if (isAbortError(error) || attempt === SOURCE_VIEWER_MAX_ATTEMPTS - 1) {
        throw error;
      }
      lastError = error;
    }
    await delay(SOURCE_VIEWER_RETRY_DELAY_MS * (attempt + 1), signal);
  }
  throw lastError instanceof Error ? lastError : new ApiUnavailableError();
}

/**
 * Fetch source viewer content using the generated API client.
 * Returns typed response from the OpenAPI schema.
 * Supports optional fetchImpl for testing (uses direct fetch when provided).
 */
export async function fetchSourceViewer(
  citation: SourceViewerCitation,
  options?: { signal?: AbortSignal; fetchImpl?: typeof fetch },
): Promise<SourceViewerClientResponse> {
  // If fetchImpl is provided (for testing), use direct fetch
  if (options?.fetchImpl) {
    const fetchImpl = options.fetchImpl;
    const response = await fetchSourceViewerWithRetry(
      fetchImpl,
      `${API_BASE_PATH}/documents/${encodeURIComponent(citation.document_id)}/citations/${encodeURIComponent(citation.citation_id)}/source`,
      options?.signal,
    );

    if (response.status === 401) {
      throw new ApiSessionExpiredError();
    }
    const body: unknown = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (CITATION_UNAVAILABLE_STATUSES.has(response.status)) {
        return { status: 'not_available' };
      }
      if (isRecord(body) && body.status === 'not_available') {
        return { status: 'not_available' };
      }
      throw sourceViewerErrorForStatus(response.status) ?? new ApiUnavailableError();
    }

    return body as SourceViewerResponse;
  }

  // Otherwise use the generated API client. Retry only safe GETs for transient
  // 429/503 responses and transient network failures; 401s and non-transient
  // failures are surfaced immediately.
  for (let attempt = 0; attempt < SOURCE_VIEWER_MAX_ATTEMPTS; attempt += 1) {
    try {
      const { data, error, response } = await api.GET(
        '/documents/{document_id}/citations/{citation_id}/source',
        {
          params: {
            path: {
              document_id: citation.document_id,
              citation_id: citation.citation_id,
            },
          },
          signal: options?.signal,
        },
      );

      if (response.status === 401) {
        throw new ApiSessionExpiredError();
      }
      if (error || !response.ok) {
        // Cross-company, unauthorized, and unavailable citations must never expose
        // another company's content; surface them as not available instead.
        if (CITATION_UNAVAILABLE_STATUSES.has(response.status)) {
          return { status: 'not_available' };
        }
        if (error && typeof error === 'object' && 'status' in error && error.status === 'not_available') {
          return { status: 'not_available' };
        }
        const transient = sourceViewerErrorForStatus(response.status);
        if (transient && attempt < SOURCE_VIEWER_MAX_ATTEMPTS - 1) {
          await delay(SOURCE_VIEWER_RETRY_DELAY_MS * (attempt + 1), options?.signal);
          continue;
        }
        throw transient ?? new ApiUnavailableError();
      }

      return data;
    } catch (error) {
      if (error instanceof ApiSessionExpiredError || error instanceof ApiSourceViewerError) {
        throw error;
      }
      if (isAbortError(error) || attempt === SOURCE_VIEWER_MAX_ATTEMPTS - 1) {
        throw error instanceof Error ? error : new ApiUnavailableError();
      }
      await delay(SOURCE_VIEWER_RETRY_DELAY_MS * (attempt + 1), options?.signal);
    }
  }

  throw new ApiUnavailableError();
}

/**
 * Fetch original document link using the generated API client.
 * Returns typed response from the OpenAPI schema.
 * Supports optional fetchImpl for testing (uses direct fetch when provided).
 */
export async function fetchOriginalDocument(
  citation: SourceViewerCitation,
  options?: { signal?: AbortSignal; fetchImpl?: typeof fetch },
): Promise<SourceViewerOriginalResponse> {
  // If fetchImpl is provided (for testing), use direct fetch
  if (options?.fetchImpl) {
    const fetchImpl = options.fetchImpl;
    const response = await fetchImpl(
      `${API_BASE_PATH}/documents/${encodeURIComponent(citation.document_id)}/citations/${encodeURIComponent(citation.citation_id)}/source/original`,
      {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal: options?.signal,
      },
    );

    if (response.status === 401) {
      throw new ApiSessionExpiredError();
    }
    if (!response.ok) {
      throw new ApiUnavailableError();
    }

    return response.json() as Promise<SourceViewerOriginalResponse>;
  }

  // Otherwise use the generated API client
  const { data, error, response } = await api.GET(
    '/documents/{document_id}/citations/{citation_id}/source/original',
    {
      params: {
        path: {
          document_id: citation.document_id,
          citation_id: citation.citation_id,
        },
      },
      signal: options?.signal,
    },
  );

  if (response.status === 401) {
    throw new ApiSessionExpiredError();
  }
  if (error || !response.ok) {
    throw new ApiUnavailableError();
  }

  return data as SourceViewerOriginalResponse;
}

export async function reportWrongSource(
  citationReference: unknown,
  options?: { signal?: AbortSignal; fetchImpl?: typeof fetch },
): Promise<void> {
  const fetchImpl = options?.fetchImpl ?? fetch;
  const response = await fetchImpl(`${API_BASE_PATH}/report-wrong-source`, {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ citation_reference: citationReference }),
    signal: options?.signal,
  });

  if (response.status === 401) {
    throw new ApiSessionExpiredError();
  }
  if (!response.ok) {
    throw new ApiUnavailableError();
  }
}
