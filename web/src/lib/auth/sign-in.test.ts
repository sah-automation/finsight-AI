import { describe, expect, it, vi } from 'vitest';

import type { CurrentUser } from '@/lib/auth/current-user';
import {
  mapSignInError,
  parseCompletePasswordResetPayload,
  parseSignInCredentials,
  signInWithService,
} from '@/lib/auth/sign-in';
import type { SessionService } from '@/lib/auth/session-service';
import { BackendUnavailableError, SessionRejectedError, SignInError } from '@/lib/auth/types';

function user(permissions: string[]): CurrentUser {
  return {
    company_id: 'company-1',
    company_name: 'Acme',
    company_display_name: 'Acme',
    role: 'company_admin',
    role_id: 'company_admin',
    role_name: 'Company Admin',
    permissions,
    category_permissions: {},
  };
}

describe('sign-in request handling', () => {
  it('accepts a trimmed email and password', () => {
    expect(parseSignInCredentials({ email: ' user@example.com ', password: 'secret' })).toEqual({  // pragma: allowlist secret
      email: 'user@example.com',
      password: 'secret',  // pragma: allowlist secret
    });
  });

  it('rejects missing, malformed or oversized credentials', () => {
    expect(parseSignInCredentials(null)).toBeNull();
    expect(parseSignInCredentials({ email: '', password: 'secret' })).toBeNull();  // pragma: allowlist secret
    expect(parseSignInCredentials({ email: 'user@example.com' })).toBeNull();
    expect(parseSignInCredentials({ email: 'not-an-email', password: 'secret' })).toBeNull();  // pragma: allowlist secret
    expect(
      parseSignInCredentials({ email: 'user@example.com', password: 'x'.repeat(1_025) }), // pragma: allowlist secret
    ).toBeNull();
  });

  it('parses complete-password-reset payloads', () => {
    const payload = { username: ' user@example.com ', newPassword: 'NewPass123!' }; // pragma: allowlist secret
    expect(parseCompletePasswordResetPayload(payload)).toEqual({
      username: 'user@example.com',
      newPassword: 'NewPass123!', // pragma: allowlist secret
    });
    const withInvitation = {
      username: 'user@example.com',
      newPassword: 'NewPass123!', // pragma: allowlist secret
      invitation_code: 'inv-1',
    };
    expect(parseCompletePasswordResetPayload(withInvitation)).toEqual({
      username: 'user@example.com',
      newPassword: 'NewPass123!', // pragma: allowlist secret
      invitation_code: 'inv-1',
    });
    expect(parseCompletePasswordResetPayload({ username: 'bad', newPassword: 'x' })).toBeNull(); // pragma: allowlist secret
    expect(parseCompletePasswordResetPayload({ username: 'user@example.com', newPassword: '' })).toBeNull(); // pragma: allowlist secret
  });

  it('maps identity failures to approved codes and safe statuses', () => {
    expect(mapSignInError(new SignInError('invalid_credentials'))).toEqual({
      code: 'invalid_credentials',
      status: 401,
    });
    expect(mapSignInError(new SignInError('account_locked'))).toEqual({
      code: 'account_locked',
      status: 423,
    });
    expect(mapSignInError(new BackendUnavailableError())).toEqual({
      code: 'temporarily_unavailable',
      status: 503,
    });
    expect(mapSignInError(new Error('raw provider text'))).toEqual({
      code: 'temporarily_unavailable',
      status: 503,
    });
  });

  it('maps session rejection to the new session_rejected code and 403 status', () => {
    // Per spec: rejected session always maps to HTTP 403 regardless of backend status (401/403)
    expect(mapSignInError(new SessionRejectedError(401))).toEqual({
      code: 'session_rejected',
      status: 403,
    });
    expect(mapSignInError(new SessionRejectedError(403))).toEqual({
      code: 'session_rejected',
      status: 403,
    });
  });

  it('returns the permission-derived landing path without exposing user data', async () => {
    const executive = {
      signIn: vi.fn(async () => ({
        kind: 'signed_in',
        session: { sessionId: 'session-1', user: user(['read']), record: {} },
      })),
    } as unknown as SessionService;
    const admin = {
      signIn: vi.fn(async () => ({
        kind: 'signed_in',
        session: { sessionId: 'session-2', user: user(['manage_settings']), record: {} },
      })),
    } as unknown as SessionService;

    expect(await signInWithService(executive, { email: 'a@b.com', password: 'x' })).toEqual({
      kind: 'signed_in',
      sessionId: 'session-1',
      redirectTo: '/ask',
    });
    expect(await signInWithService(admin, { email: 'a@b.com', password: 'x' })).toEqual({
      kind: 'signed_in',
      sessionId: 'session-2',
      redirectTo: '/settings',
    });
  });

  it('returns a password-reset challenge outcome when the identity provider requires it', async () => {
    const svc = {
      signIn: vi.fn(async () => ({ kind: 'new_password_required', username: 'user@example.com' })),
    } as unknown as SessionService;

    expect(await signInWithService(svc, { email: 'user@example.com', password: 'temp' })).toEqual({  // pragma: allowlist secret
      kind: 'new_password_required',
      username: 'user@example.com',
    });
  });
});
