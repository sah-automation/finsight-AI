import 'server-only';

/** Auth request bodies are small JSON documents; larger ones are rejected before parsing. */
export const MAX_AUTH_BODY_BYTES = 8_192;

/** Longest email address accepted in an auth request body. */
export const MAX_EMAIL_LENGTH = 320;

/** Longest password accepted in an auth request body. */
export const MAX_PASSWORD_LENGTH = 1_024;

/** A JSON error response with the approved shape, never cached. */
export function jsonError(code: string, status: number): Response {
  return Response.json({ error: code }, { status, headers: { 'Cache-Control': 'no-store' } });
}

/** The outcome of reading a bounded JSON request body. */
export type JsonBodyResult =
  | { ok: true; payload: unknown }
  | { ok: false; response: Response };

/** Read a bounded JSON body, answering 400 instead of throwing on malformed input. */
export async function readJsonBody(request: Request): Promise<JsonBodyResult> {
  const contentLength = Number(request.headers.get('content-length') ?? '0');
  if (Number.isFinite(contentLength) && contentLength > MAX_AUTH_BODY_BYTES) {
    return { ok: false, response: jsonError('invalid_request', 400) };
  }

  try {
    return { ok: true, payload: await request.json() };
  } catch {
    return { ok: false, response: jsonError('invalid_request', 400) };
  }
}

/** The request body as a record, or null when it is not an object. */
export function asRecord(payload: unknown): Record<string, unknown> | null {
  if (!payload || typeof payload !== 'object') {
    return null;
  }
  return payload as Record<string, unknown>;
}

/** A trimmed string field from a request body; empty when absent or not a string. */
export function trimmedField(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

/** A string field from a request body, kept verbatim; empty when absent or not a string. */
export function rawField(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

/** True when the value is an email address within the accepted length. */
export function isEmailAddress(value: string): boolean {
  return Boolean(value) && value.length <= MAX_EMAIL_LENGTH && value.includes('@');
}
