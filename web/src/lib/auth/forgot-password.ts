import 'server-only';

import { BackendUnavailableError, ForgotPasswordError } from '@/lib/auth/types';
import {
  asRecord,
  isEmailAddress,
  MAX_PASSWORD_LENGTH,
  rawField,
  trimmedField,
} from '@/lib/auth/route-body';
import type { ForgotPasswordErrorCode } from '@/lib/messages';

/** Request body for asking Cognito to email a reset code. */
export interface ForgotPasswordPayload {
  email: string;
}

/** Request body for completing a password reset with the emailed code. */
export interface ConfirmForgotPasswordPayload {
  username: string;
  code: string;
  newPassword: string;
}

/** A forgot-password failure mapped to a safe, user-facing code and HTTP status. */
export interface ForgotPasswordFailure {
  code: ForgotPasswordErrorCode;
  status: number;
}

const MAX_CODE_LENGTH = 64;

const statusByCode: Record<ForgotPasswordErrorCode, number> = {
  invalid_request: 400,
  invalid_code: 400,
  expired_code: 400,
  password_policy_violation: 400,
  temporarily_unavailable: 503,
};

/** Parse and validate a forgot-password request body. */
export function parseForgotPasswordPayload(payload: unknown): ForgotPasswordPayload | null {
  const record = asRecord(payload);
  if (!record) {
    return null;
  }
  const email = trimmedField(record.email);
  if (!isEmailAddress(email)) {
    return null;
  }
  return { email };
}

/** Parse and validate a confirm-forgot-password request body. */
export function parseConfirmForgotPasswordPayload(
  payload: unknown,
): ConfirmForgotPasswordPayload | null {
  const record = asRecord(payload);
  if (!record) {
    return null;
  }
  const username = trimmedField(record.username);
  const code = trimmedField(record.code);
  const newPassword = rawField(record.newPassword);  // pragma: allowlist secret
  if (
    !isEmailAddress(username) ||
    !code ||
    !newPassword ||
    newPassword.length > MAX_PASSWORD_LENGTH ||
    code.length > MAX_CODE_LENGTH
  ) {
    return null;
  }
  return { username, code, newPassword };
}

/** Map provider failures onto the approved forgot-password codes and safe statuses. */
export function mapForgotPasswordError(error: unknown): ForgotPasswordFailure {
  if (error instanceof ForgotPasswordError) {
    return { code: error.code, status: statusByCode[error.code] };
  }
  if (error instanceof BackendUnavailableError) {
    return { code: 'temporarily_unavailable', status: 503 };
  }
  return { code: 'temporarily_unavailable', status: 503 };
}
