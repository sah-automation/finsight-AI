import { beforeEach, describe, expect, it, vi } from 'vitest';

const serviceMocks = vi.hoisted(() => ({
  signIn: vi.fn(),
}));

vi.mock('@/lib/auth/session-factory', () => ({
  getSessionService: () => serviceMocks,
}));

vi.mock('@/lib/config/server-config', () => ({
  getServerConfig: () => ({
    nodeEnv: 'test',
    sessionCookieName: 'test-cookie',
    sessionCookieDomain: undefined,
    sessionCookieSecure: false,
    sessionCookieSameSite: 'lax',
    sessionTtlSeconds: 3600,
    sessionRefreshAheadSeconds: 60,
    cognitoRegion: 'us-east-1',
    cognitoUserPoolId: 'test-pool',
    cognitoClientId: 'test-client',
    backendApiUrl: 'https://api.example.com',
    backendRequestTimeoutMs: 5000,
    awsRegion: 'us-east-1',
    sessionStore: 'memory',
    apiTarget: 'mock',
  }),
}));

import { POST } from '@/app/api/auth/sign-in/route';
import { SessionRejectedError, BackendUnavailableError } from '@/lib/auth/types';

function request(body: unknown): Request {
  return new Request('http://localhost/api/auth/sign-in', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

describe('POST /api/auth/sign-in', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('returns session_rejected when current-user client throws SessionRejectedError (401)', async () => {
    serviceMocks.signIn.mockRejectedValueOnce(new SessionRejectedError(401));

    const response = await POST(request({ email: 'user@example.com', password: 'secret' })); // pragma: allowlist secret

    expect(response.status).toBe(403);
    await expect(response.json()).resolves.toEqual({ error: 'session_rejected' });
  });

  it('returns session_rejected when current-user client throws SessionRejectedError (403)', async () => {
    serviceMocks.signIn.mockRejectedValueOnce(new SessionRejectedError(403));

    const response = await POST(request({ email: 'user@example.com', password: 'secret' })); // pragma: allowlist secret

    expect(response.status).toBe(403);
    await expect(response.json()).resolves.toEqual({ error: 'session_rejected' });
  });

  it('returns temporarily_unavailable when backend is unavailable', async () => {
    serviceMocks.signIn.mockRejectedValueOnce(new BackendUnavailableError());

    const response = await POST(request({ email: 'user@example.com', password: 'secret' })); // pragma: allowlist secret

    expect(response.status).toBe(503);
    await expect(response.json()).resolves.toEqual({ error: 'temporarily_unavailable' });
  });

  it('rejects a malformed request', async () => {
    const response = await POST(request({ email: 'not-an-email' }));

    expect(response.status).toBe(400);
    await expect(response.json()).resolves.toEqual({ error: 'invalid_request' });
    expect(serviceMocks.signIn).not.toHaveBeenCalled();
  });

  it('does not cache the response', async () => {
    serviceMocks.signIn.mockResolvedValueOnce({
      kind: 'signed_in',
      sessionId: 'session-1',
      redirectTo: '/ask',
    });

    const response = await POST(request({ email: 'user@example.com', password: 'secret' })); // pragma: allowlist secret

    expect(response.headers.get('Cache-Control')).toBe('no-store');
  });
});
