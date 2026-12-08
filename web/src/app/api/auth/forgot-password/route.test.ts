import { beforeEach, describe, expect, it, vi } from 'vitest';

const serviceMocks = vi.hoisted(() => ({
  forgotPassword: vi.fn(async () => {}),
}));

vi.mock('@/lib/auth/session-factory', () => ({
  getSessionService: () => serviceMocks,
}));

import { POST } from '@/app/api/auth/forgot-password/route';
import { ForgotPasswordError } from '@/lib/auth/types';

function request(body: unknown): Request {
  return new Request('http://localhost/api/auth/forgot-password', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

describe('POST /api/auth/forgot-password', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('asks the provider to send a reset code', async () => {
    const response = await POST(request({ email: 'user@example.com' }));

    expect(response.status).toBe(200);
    await expect(response.json()).resolves.toMatchObject({ success: true });
    expect(serviceMocks.forgotPassword).toHaveBeenCalledWith('user@example.com');
  });

  it('answers the same way for an unregistered address', async () => {
    // The Cognito adapter maps an unknown address to invalid_request, which
    // must look identical to a successful request.
    serviceMocks.forgotPassword.mockRejectedValueOnce(
      new ForgotPasswordError('invalid_request'),
    );

    const response = await POST(request({ email: 'nobody@example.com' }));

    expect(response.status).toBe(200);
    await expect(response.json()).resolves.toMatchObject({ success: true });
  });

  it('reports a provider outage, which is not address-dependent', async () => {
    serviceMocks.forgotPassword.mockRejectedValueOnce(
      new ForgotPasswordError('temporarily_unavailable'),
    );

    const response = await POST(request({ email: 'user@example.com' }));

    expect(response.status).toBe(503);
    await expect(response.json()).resolves.toEqual({ error: 'temporarily_unavailable' });
  });

  it('rejects a malformed request', async () => {
    const response = await POST(request({ email: 'not-an-email' }));

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'invalid_request' });
    expect(serviceMocks.forgotPassword).not.toHaveBeenCalled();
  });

  it('rejects a body that is not JSON', async () => {
    const response = await POST(
      new Request('http://localhost/api/auth/forgot-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: 'not-json',
      }),
    );

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'invalid_request' });
  });

  it('does not cache the response', async () => {
    const response = await POST(request({ email: 'user@example.com' }));

    expect(response.headers.get('Cache-Control')).toBe('no-store');
  });
});
