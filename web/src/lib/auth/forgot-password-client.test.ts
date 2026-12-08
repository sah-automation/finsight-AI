import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  confirmReset,
  forgotPasswordErrorMessage,
  requestResetCode,
} from '@/lib/auth/forgot-password-client';
import { messages } from '@/lib/messages';

const originalFetch = global.fetch;

describe('forgot-password client', () => {
  afterEach(() => {
    global.fetch = originalFetch;
  });

  it('posts the trimmed address to the BFF', async () => {
    const fetchMock = vi.fn(async () => Response.json({ success: true }));
    global.fetch = fetchMock as typeof fetch;

    await expect(requestResetCode(' user@example.com ')).resolves.toEqual({ kind: 'sent' });

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/api/auth/forgot-password');
    expect(JSON.parse(String(init.body))).toEqual({ email: 'user@example.com' });
  });

  it('reports an invalid code without leaking provider text', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ error: 'invalid_code' }, { status: 400 }),
    ) as typeof fetch;

    await expect(confirmReset('user@example.com', '000000', 'NewPass123!')).resolves.toEqual({
      kind: 'failed',
      code: 'invalid_code',
    });
  });

  it('returns the sign-in path the BFF asked for after a reset', async () => {
    const fetchMock = vi.fn(async () =>
      Response.json({ success: true, message: 'Password reset.', redirectTo: '/sign-in' }),
    );
    global.fetch = fetchMock as typeof fetch;

    await expect(confirmReset('user@example.com', '123456', 'NewPass123!')).resolves.toEqual({
      kind: 'reset',
      redirectTo: '/sign-in',
    });
  });

  it('refuses an off-site redirect path', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ success: true, redirectTo: 'https://example.com/steal' }),
    ) as typeof fetch;

    await expect(confirmReset('user@example.com', '123456', 'NewPass123!')).resolves.toEqual({
      kind: 'reset',
      redirectTo: '/sign-in',
    });
  });

  it('treats an unknown error code as a temporary outage', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ error: 'NotAuthorizedException' }, { status: 400 }),
    ) as typeof fetch;

    await expect(requestResetCode('user@example.com')).resolves.toEqual({
      kind: 'failed',
      code: 'temporarily_unavailable',
    });
  });

  it('treats a network failure as a temporary outage', async () => {
    global.fetch = vi.fn(async () => {
      throw new TypeError('Failed to fetch');
    }) as typeof fetch;

    await expect(requestResetCode('user@example.com')).resolves.toEqual({
      kind: 'failed',
      code: 'temporarily_unavailable',
    });
  });

  it('maps every approved code to approved copy', () => {
    expect(forgotPasswordErrorMessage('invalid_code')).toBe(
      messages.signIn.forgotPasswordInvalidCode,
    );
    expect(forgotPasswordErrorMessage('expired_code')).toBe(
      messages.signIn.forgotPasswordExpiredCode,
    );
    expect(forgotPasswordErrorMessage('password_policy_violation')).toBe(
      messages.signIn.forgotPasswordPasswordPolicy,
    );
  });
});
