import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  BFF_LOG_FIELDS,
  buildBffLogRecord,
  emitBffLog,
  hashLogIdentifier,
  normalizeLogEndpoint,
} from '@/lib/logging/bff-logger';

const RAW_COMPANY_ID = 'aacd404c-30bf-49ec-8675-985b1c308a2e';
const RAW_USER_ID = 'user-7f4c2d81-9e10-4b6a-8f31-7d2c5b0a1e44';
const SECRET_QUESTION = 'What is our Q3 gross margin for the Apex Freight contract?'; // pragma: allowlist secret
const SECRET_DOCUMENT_TEXT = 'Confidential bank statement opening balance 4,200,000 USD.'; // pragma: allowlist secret

function capture() {
  const lines: string[] = [];
  const sink = (line: string) => lines.push(line);
  return { lines, sink };
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe('BFF logger allow-list', () => {
  it('declares exactly the eight ticket fields', () => {
    expect([...BFF_LOG_FIELDS]).toEqual([
      'request_id',
      'user_id_hash',
      'company_id_hash',
      'role',
      'endpoint',
      'status_code',
      'latency_ms',
      'cache_hit',
    ]);
  });

  it('hashes identifiers deterministically and never keeps the raw value', () => {
    const record = buildBffLogRecord({
      requestId: 'req-1',
      userId: RAW_USER_ID,
      companyId: RAW_COMPANY_ID,
      role: 'corporate_finance_planners',
      endpoint: '/api/backend/kpis',
      statusCode: 200,
      latencyMs: 12.6,
    });

    expect(record.user_id_hash).toBe(hashLogIdentifier(RAW_USER_ID));
    expect(record.company_id_hash).toBe(hashLogIdentifier(RAW_COMPANY_ID));
    expect(record.user_id_hash).toMatch(/^[0-9a-f]{16}$/);
    expect(JSON.stringify(record)).not.toContain(RAW_USER_ID);
    expect(JSON.stringify(record)).not.toContain(RAW_COMPANY_ID);
    expect(record.latency_ms).toBe(13);
  });

  it('strips query strings from the endpoint field', () => {
    expect(normalizeLogEndpoint('/api/backend/ask?question=secret')).toBe('/api/backend/ask');
    expect(normalizeLogEndpoint('')).toBe('/api/backend');
  });
});

describe('runtime enforcement (dev/test)', () => {
  it('throws before emitting a forbidden raw identifier field', () => {
    const { lines, sink } = capture();

    expect(() =>
      emitBffLog(
        {
          request_id: 'req-2',
          endpoint: '/api/backend/documents',
          status_code: 200,
          latency_ms: 5,
          cache_hit: false,
          company_id: RAW_COMPANY_ID,
        },
        sink,
      ),
    ).toThrow(/company_id/);
    expect(lines).toHaveLength(0);
  });

  it('throws on any non-allow-listed field', () => {
    expect(() =>
      emitBffLog(
        {
          request_id: 'req-3',
          endpoint: '/api/backend/kpis',
          status_code: 200,
          latency_ms: 5,
          cache_hit: false,
          question: SECRET_QUESTION,
        },
        () => undefined,
      ),
    ).toThrow(/question/);
  });

  it('refuses a raw identifier disguised as a hash field', () => {
    expect(() =>
      emitBffLog(
        {
          request_id: 'req-4',
          endpoint: '/api/backend/kpis',
          status_code: 200,
          latency_ms: 5,
          cache_hit: false,
          company_id_hash: RAW_COMPANY_ID,
        },
        () => undefined,
      ),
    ).toThrow(/company_id_hash/);
  });
});

describe('production enforcement', () => {
  it('drops forbidden fields instead of emitting them', () => {
    vi.stubEnv('NODE_ENV', 'production');
    const { lines, sink } = capture();

    emitBffLog(
      {
        request_id: 'req-5',
        endpoint: '/api/backend/kpis',
        status_code: 200,
        latency_ms: 5,
        cache_hit: false,
        company_id: RAW_COMPANY_ID,
        question: SECRET_QUESTION,
      },
      sink,
    );

    expect(lines).toHaveLength(1);
    expect(lines[0]).not.toContain(RAW_COMPANY_ID);
    expect(lines[0]).not.toContain(SECRET_QUESTION);
    expect(Object.keys(JSON.parse(lines[0]!))).toEqual([
      'request_id',
      'endpoint',
      'status_code',
      'latency_ms',
      'cache_hit',
    ]);
  });

  it('canary: question text, document content and raw company data never reach a record', () => {
    vi.stubEnv('NODE_ENV', 'production');
    const { lines, sink } = capture();

    // Callers cannot reach the sink with a wider object by accident: the
    // cast only simulates a compromised/hand-built record.
    const hostile = {
      ...buildBffLogRecord({
        requestId: 'canary-1',
        companyId: RAW_COMPANY_ID,
        endpoint: '/api/backend/ask',
        statusCode: 200,
        latencyMs: 42,
        cacheHit: false,
      }),
      question: SECRET_QUESTION,
      document_text: SECRET_DOCUMENT_TEXT,
      company_id: RAW_COMPANY_ID,
    } as Record<string, unknown>;

    emitBffLog(hostile, sink);

    const emitted = lines.join('\n');
    expect(emitted).not.toContain(SECRET_QUESTION);
    expect(emitted).not.toContain(SECRET_DOCUMENT_TEXT);
    expect(emitted).not.toContain(RAW_COMPANY_ID);
    expect(emitted).toContain(hashLogIdentifier(RAW_COMPANY_ID));
  });
});
