import { createHash, randomUUID } from 'node:crypto';

import 'server-only';

import allowListDocument from './allow-list.json';

/**
 * The only fields the web BFF may emit to any log sink.
 *
 * The list is shared with the Python contract test as JSON so a single file
 * governs both consumers. Raw identifiers are deliberately absent: callers pass
 * ids to {@link buildBffLogRecord}, which hashes them before emission.
 */
type BffLogField =
  | 'request_id'
  | 'user_id_hash'
  | 'company_id_hash'
  | 'role'
  | 'endpoint'
  | 'status_code'
  | 'latency_ms'
  | 'cache_hit';

const allowDocument = allowListDocument as { version: number; fields: BffLogField[] };

export const BFF_LOG_FIELDS: readonly BffLogField[] = allowDocument.fields;
const ALLOWED_FIELDS = new Set<string>(BFF_LOG_FIELDS);

if (allowDocument.version !== 1 || BFF_LOG_FIELDS.length !== 8) {
  throw new Error('BFF log allow-list must declare version 1 and exactly eight fields');
}
if (ALLOWED_FIELDS.size !== BFF_LOG_FIELDS.length) {
  throw new Error('BFF log allow-list must not contain duplicate fields');
}

const HASH_PATTERN = /^[0-9a-f]{16}$/;

export interface BffLogInput {
  requestId: string;
  userId?: string | null;
  companyId?: string | null;
  role?: string | null;
  endpoint: string;
  statusCode: number;
  latencyMs: number;
  cacheHit?: boolean;
}

export interface BffLogRecord {
  request_id: string;
  user_id_hash?: string;
  company_id_hash?: string;
  role?: string;
  endpoint: string;
  status_code: number;
  latency_ms: number;
  cache_hit: boolean;
}

export type BffLogSink = (line: string) => void;

/** Stable, truncated SHA-256 used for identifiers that may appear in logs. */
export function hashLogIdentifier(value: string): string {
  return createHash('sha256').update(value, 'utf8').digest('hex').slice(0, 16);
}

/** Reduce a request path to its endpoint form, never carrying query content. */
export function normalizeLogEndpoint(endpoint: string): string {
  const pathOnly = endpoint.split(/[?#]/, 1)[0] ?? '';
  const trimmed = pathOnly.trim();
  if (!trimmed) {
    return '/api/backend';
  }
  return trimmed.startsWith('/') ? trimmed : `/${trimmed}`;
}

/** Endpoint label for one BFF proxy path, with segments percent-encoded. */
export function backendEndpoint(segments: readonly string[]): string {
  if (segments.length === 0) {
    return '/api/backend';
  }
  return `/api/backend/${segments.map((segment) => encodeURIComponent(segment)).join('/')}`;
}

function optionalHash(value: string | null | undefined): string | undefined {
  const trimmed = value?.trim();
  return trimmed ? hashLogIdentifier(trimmed) : undefined;
}

function requireHashFormat(record: BffLogRecord): void {
  for (const field of ['user_id_hash', 'company_id_hash'] as const) {
    const value = record[field];
    if (value !== undefined && !HASH_PATTERN.test(value)) {
      throw new Error(`${field} must be a 16-character lower-case hex digest`);
    }
  }
}

export function buildBffLogRecord(input: BffLogInput): BffLogRecord {
  if (!input.requestId.trim()) {
    throw new Error('request_id must be non-empty');
  }
  if (!Number.isInteger(input.statusCode) || input.statusCode < 100 || input.statusCode > 599) {
    throw new Error('status_code must be an integer between 100 and 599');
  }
  if (!Number.isFinite(input.latencyMs) || input.latencyMs < 0) {
    throw new Error('latency_ms must be a non-negative number');
  }

  const record: BffLogRecord = {
    request_id: input.requestId,
    endpoint: normalizeLogEndpoint(input.endpoint),
    status_code: input.statusCode,
    latency_ms: Math.round(input.latencyMs),
    cache_hit: input.cacheHit === true,
  };
  const userIdHash = optionalHash(input.userId);
  if (userIdHash) {
    record.user_id_hash = userIdHash;
  }
  const companyIdHash = optionalHash(input.companyId);
  if (companyIdHash) {
    record.company_id_hash = companyIdHash;
  }
  if (input.role?.trim()) {
    record.role = input.role.trim();
  }
  requireHashFormat(record);
  return record;
}

export function forbiddenLogFields(record: Record<string, unknown>): string[] {
  return Object.keys(record).filter((key) => !ALLOWED_FIELDS.has(key));
}

export function isStrictLogEnvironment(env: NodeJS.ProcessEnv = process.env): boolean {
  return env.NODE_ENV !== 'production';
}

/**
 * Emits one JSON line containing only allow-listed fields.
 *
 * In development and test a forbidden key throws before anything is emitted;
 * in production the same key is stripped so a caller bug can never break a
 * request or leak a field. Raw identifiers can only travel as their hashed
 * forms because any other key is dropped or rejected.
 */
export function emitBffLog(
  record: BffLogRecord | Record<string, unknown>,
  sink: BffLogSink = (line) => console.log(line),
  env: NodeJS.ProcessEnv = process.env,
): void {
  const forbidden = forbiddenLogFields(record as Record<string, unknown>);
  if (forbidden.length > 0) {
    if (isStrictLogEnvironment(env)) {
      throw new Error(`Forbidden BFF log field(s): ${forbidden.join(', ')}`);
    }
    const safe: Record<string, unknown> = {};
    for (const field of BFF_LOG_FIELDS) {
      if (field in record) {
        safe[field] = record[field];
      }
    }
    requireHashFormat(safe as unknown as BffLogRecord);
    sink(JSON.stringify(safe));
    return;
  }
  requireHashFormat(record as unknown as BffLogRecord);
  sink(JSON.stringify(record));
}

/** Request correlation id generated by the BFF, never taken from the caller. */
export function newRequestId(): string {
  return randomUUID();
}
