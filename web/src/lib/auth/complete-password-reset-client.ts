'use client';

import { isSafeRedirect } from '@/lib/auth/redirect';
import { isSignInErrorCode, type SignInErrorCode } from '@/lib/messages';

/** Outcome of completing a forced password change through the BFF. */
export type CompletePasswordResetResult =
  | { kind: 'signed_in'; redirectTo: string }
  | { kind: 'failed'; code: SignInErrorCode; field?: 'password' };

interface ErrorBody {
  error?: unknown;
}

interface SuccessBody {
  redirectTo?: unknown;
}

/** Complete the forced new-password challenge through the BFF. */
export async function completePasswordReset(payload: {
  username: string;
  newPassword: string;
  session?: string;
  invitationCode?: string;
}): Promise<CompletePasswordResetResult> {
  try {
    const response = await fetch('/api/auth/complete-password-reset', {
      method: 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: payload.username,
        newPassword: payload.newPassword,
        session: payload.session,
        invitation_code: payload.invitationCode,
      }),
    });
    const body = (await response.json().catch(() => null)) as
      | SuccessBody
      | ErrorBody
      | null;
    const redirectTo = (body as SuccessBody | null)?.redirectTo;

    if (response.ok && isSafeRedirect(redirectTo)) {
      return { kind: 'signed_in', redirectTo };
    }

    const code = isSignInErrorCode((body as ErrorBody | null)?.error)
      ? (body as ErrorBody).error as SignInErrorCode
      : 'temporarily_unavailable';
    if (code === 'invalid_request') {
      return { kind: 'failed', code, field: 'password' };
    }
    return { kind: 'failed', code };
  } catch {
    return { kind: 'failed', code: 'temporarily_unavailable' };
  }
}
