import { beforeEach, describe, expect, it, vi } from 'vitest';

const serviceMocks = vi.hoisted(() => ({
  confirmForgotPassword: vi.fn(async () => {}),
}));

vi.mock('@/lib/auth/session-factory', () => ({
  getSessionService: () => serviceMocks,
}));

import { POST } from '@/app/api/auth/confirm-forgot-password/route';
import { ForgotPasswordError } from '@/lib/auth/types';

function request(body: unknown): Request {
  return new Request('http://localhost/api/auth/confirm-forgot-password', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

const VALID_BODY = {
  username: 'user@example.com',
  code: '123456',
  newPassword: 'NewPass123!',  // pragma: allowlist secret
};

describe('POST /api/auth/confirm-forgot-password', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('confirms the reset and points the browser back to sign-in', async () => {
    const response = await POST(request(VALID_BODY));

    expect(response.status).toBe(200);
    await expect(response.json()).resolves.toMatchObject({
      success: true,
      redirectTo: '/sign-in',
    });
    expect(serviceMocks.confirmForgotPassword).toHaveBeenCalledWith(
      'user@example.com',
      '123456',
      'NewPass123!',
    );
  });

  it('reports an invalid code', async () => {
    serviceMocks.confirmForgotPassword.mockRejectedValueOnce(
      new ForgotPasswordError('invalid_code'),
    );

    const response = await POST(request(VALID_BODY));

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'invalid_code' });
  });

  it('reports an expired code', async () => {
    serviceMocks.confirmForgotPassword.mockRejectedValueOnce(
      new ForgotPasswordError('expired_code'),
    );

    const response = await POST(request(VALID_BODY));

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'expired_code' });
  });

  it('reports a password that breaks the policy', async () => {
    serviceMocks.confirmForgotPassword.mockRejectedValueOnce(
      new ForgotPasswordError('password_policy_violation'),
    );

    const response = await POST(request(VALID_BODY));

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'password_policy_violation' });
  });

  it('reports a provider outage without leaking provider text', async () => {
    serviceMocks.confirmForgotPassword.mockRejectedValueOnce(new Error('raw provider text'));

    const response = await POST(request(VALID_BODY));

    expect(response.status).toBe(503);
    await expect(response.json()).resolves.toEqual({ error: 'temporarily_unavailable' });
  });

  it('rejects a request that is missing the code', async () => {
    const response = await POST(request({ username: 'user@example.com', newPassword: 'NewPass123!' }));  // pragma: allowlist secret

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'invalid_request' });
    expect(serviceMocks.confirmForgotPassword).not.toHaveBeenCalled();
  });
});
