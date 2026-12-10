import 'server-only';

import { BackendUnavailableError, SessionRejectedError, SignInError } from '@/lib/auth/types';
import type { SessionService } from '@/lib/auth/session-service';
import { capabilitiesFor, landingPath } from '@/lib/auth/permissions';
import {
  asRecord,
  isEmailAddress,
  MAX_PASSWORD_LENGTH,
  rawField,
  trimmedField,
} from '@/lib/auth/route-body';
import type { SignInErrorCode } from '@/lib/messages';
import { HttpStatus } from '@/lib/auth/http-status';

/** Credentials posted by the sign-in form. */
export interface SignInCredentials {
  email: string;
  password: string;
  invitation_code?: string;
}

/** The outcome of a successful sign-in attempt. */
export type SignInOutcome =
  | { kind: 'signed_in'; sessionId: string; redirectTo: string }
  | { kind: 'new_password_required'; username: string; session?: string };

/** A sign-in failure mapped to a safe, user-facing code and HTTP status. */
export interface SignInFailure {
  code: SignInErrorCode;
  status: number;
}

/** Parse and validate sign-in credentials from an unknown request body. */
export function parseSignInCredentials(payload: unknown): SignInCredentials | null {
  const record = asRecord(payload);
  if (!record) {
    return null;
  }
  const email = trimmedField(record.email);
  const password = rawField(record.password);  // pragma: allowlist secret
  const invitation_code = trimmedField(record.invitation_code) || undefined;
  if (!isEmailAddress(email) || !password || password.length > MAX_PASSWORD_LENGTH) {
    return null;
  }
  if (invitation_code) {
    return { email, password, invitation_code };
  }
  return { email, password };
}

/** Request body for completing a forced password change. */
export interface CompletePasswordResetPayload {
  username: string;
  newPassword: string;
  session?: string;
  invitation_code?: string;
}

/** Parse and validate a forced password-change request body. */
export function parseCompletePasswordResetPayload(
  payload: unknown,
): CompletePasswordResetPayload | null {
  const record = asRecord(payload);
  if (!record) {
    return null;
  }
  const username = trimmedField(record.username);
  const newPassword = rawField(record.newPassword);  // pragma: allowlist secret
  const invitation_code = trimmedField(record.invitation_code) || undefined;
  if (!isEmailAddress(username) || !newPassword || newPassword.length > MAX_PASSWORD_LENGTH) {
    return null;
  }
  const session = trimmedField(record.session) || undefined;
  const result: CompletePasswordResetPayload = { username, newPassword };
  if (session) result.session = session;
  if (invitation_code) result.invitation_code = invitation_code;
  return result;
}

const statusByCode: Record<SignInErrorCode, number> = {
  invalid_request: HttpStatus.badRequest,
  invalid_credentials: HttpStatus.unauthorized,
  account_locked: HttpStatus.locked,
  account_not_confirmed: HttpStatus.forbidden,
  password_reset_required: HttpStatus.forbidden,
  session_rejected: HttpStatus.forbidden,
  temporarily_unavailable: HttpStatus.serviceUnavailable,
};

export function mapSignInError(error: unknown): SignInFailure {
  if (error instanceof SignInError) {
    return { code: error.code, status: statusByCode[error.code] };
  }
  if (error instanceof SessionRejectedError) {
    // Per spec: rejected session always maps to HTTP 403 regardless of backend status (401/403)
    return { code: 'session_rejected', status: HttpStatus.forbidden };
  }
  if (error instanceof BackendUnavailableError) {
    return { code: 'temporarily_unavailable', status: HttpStatus.serviceUnavailable };
  }
  return { code: 'temporarily_unavailable', status: HttpStatus.serviceUnavailable };
}

export async function signInWithService(
  service: SessionService,
  credentials: SignInCredentials,
): Promise<SignInOutcome> {
  const result = await service.signIn(credentials.email, credentials.password);
  if (result.kind === 'new_password_required') {
    return { kind: 'new_password_required', username: result.username, session: result.session };
  }
  return {
    kind: 'signed_in',
    sessionId: result.session.sessionId,
    redirectTo: landingPath(capabilitiesFor(result.session.user)),
  };
}

export async function completePasswordResetWithService(
  service: SessionService,
  payload: CompletePasswordResetPayload,
): Promise<{ sessionId: string; redirectTo: string }> {
  const session = await service.completeNewPasswordChallenge(payload.username, payload.newPassword, payload.session);
  return {
    sessionId: session.sessionId,
    redirectTo: landingPath(capabilitiesFor(session.user)),
  };
}
