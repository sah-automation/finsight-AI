'use client';

import {
  forgotPasswordMessage,
  isForgotPasswordErrorCode,
  type ForgotPasswordErrorCode,
} from '@/lib/messages';
import { isSafeRedirect } from '@/lib/auth/redirect';

/** Outcome of asking the BFF to send a reset code. */
export type ForgotPasswordRequestResult =
  | { kind: 'sent' }
  | { kind: 'failed'; code: ForgotPasswordErrorCode };

/** Outcome of confirming a password reset through the BFF. */
export type ConfirmForgotPasswordResult =
  | { kind: 'reset'; redirectTo: string }
  | { kind: 'failed'; code: ForgotPasswordErrorCode };

interface ErrorBody {
  error?: unknown;
}

interface SuccessBody {
  redirectTo?: unknown;
}

async function postJson(path: string, body: unknown): Promise<Response> {
  return fetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

function failureCode(body: unknown): ForgotPasswordErrorCode {
  const error = (body as ErrorBody | null)?.error;
  return isForgotPasswordErrorCode(error) ? error : 'temporarily_unavailable';
}

/** Ask the BFF to email a reset code. The BFF never reveals whether the address exists. */
export async function requestResetCode(email: string): Promise<ForgotPasswordRequestResult> {
  try {
    const response = await postJson('/api/auth/forgot-password', { email: email.trim() });
    if (response.ok) return { kind: 'sent' };
    const body = await response.json().catch(() => null);
    return { kind: 'failed', code: failureCode(body) };
  } catch {
    return { kind: 'failed', code: 'temporarily_unavailable' };
  }
}

/** Complete a password reset with the emailed code. */
export async function confirmReset(
  username: string,
  code: string,
  newPassword: string,
): Promise<ConfirmForgotPasswordResult> {
  try {
    const response = await postJson('/api/auth/confirm-forgot-password', {
      username: username.trim(),
      code: code.trim(),
      newPassword,
    });
    if (response.ok) {
      const body = (await response.json().catch(() => null)) as SuccessBody | null;
      return { kind: 'reset', redirectTo: isSafeRedirect(body?.redirectTo) ? body.redirectTo : '/sign-in' };
    }
    const body = await response.json().catch(() => null);
    return { kind: 'failed', code: failureCode(body) };
  } catch {
    return { kind: 'failed', code: 'temporarily_unavailable' };
  }
}

/** Map a forgot-password error code to its approved user-facing message. */
export function forgotPasswordErrorMessage(code: ForgotPasswordErrorCode): string {
  return forgotPasswordMessage(code) ?? 'Sign in is temporarily unavailable. Please try again in a few minutes.';
}
