/** HTTP status codes used by the auth module. */
export const HttpStatus = {
  ok: 200,
  badRequest: 400,
  unauthorized: 401,
  forbidden: 403,
  locked: 423,
  serviceUnavailable: 503,
} as const;

export type HttpStatusCode =
  | typeof HttpStatus.ok
  | typeof HttpStatus.badRequest
  | typeof HttpStatus.unauthorized
  | typeof HttpStatus.forbidden
  | typeof HttpStatus.locked
  | typeof HttpStatus.serviceUnavailable;

/** Status codes that indicate the backend rejected the session (vs unavailable). */
const SESSION_REJECTED_STATUSES: ReadonlySet<HttpStatusCode> = new Set([
  HttpStatus.unauthorized,
  HttpStatus.forbidden,
]);

/** Check if a status code represents a session rejection. */
export function isSessionRejectedStatus(status: number): boolean {
  return SESSION_REJECTED_STATUSES.has(status as HttpStatusCode);
}
