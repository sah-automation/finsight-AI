import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => {
  let capturedTask: (() => unknown) | null = null;
  let releaseForward: (() => void) | null = null;

  const forwardBffLog = vi.fn(
    () =>
      new Promise<void>((resolve) => {
        releaseForward = resolve;
      }),
  );

  return {
    after: vi.fn((task: () => unknown) => {
      capturedTask = task;
    }),
    forwardBffLog,
    takeTask: () => {
      const task = capturedTask;
      capturedTask = null;
      return task;
    },
    releaseForward: () => releaseForward?.(),
    reset: () => {
      capturedTask = null;
      releaseForward = null;
    },
  };
});

vi.mock('next/server', () => ({ after: mocks.after }));

vi.mock('@/lib/auth/cookies', () => ({
  readSessionId: async () => 'session-1',
  clearSessionCookie: async () => undefined,
}));

vi.mock('@/lib/auth/session-factory', () => ({
  getSessionService: () => ({
    resolve: async () => ({
      accessToken: 'access-token',
      userId: 'user-1',
      companyId: 'company-1',
      role: 'company_admin',
    }),
  }),
}));

vi.mock('@/lib/backend/proxy', () => ({
  proxyBackendRequest: async () => Response.json({ status: 'ok' }),
}));

vi.mock('@/lib/config/server-config', () => ({
  getServerConfig: () => ({
    apiTarget: 'backend',
    backendApiUrl: 'https://api.example.com',
    backendRequestTimeoutMs: 5000,
    awsRegion: 'us-east-1',
    webLogRoleArn: 'arn:aws:iam::1:role/r',
    webLogGroup: '/aws/finsight/web-prod',
    webLogStream: 'web-prod-bff',
    effectiveWebLogRoleArn: 'arn:aws:iam::1:role/r',
  }),
}));

vi.mock('@/lib/logging/otlp-forwarder', () => ({
  forwardBffLog: mocks.forwardBffLog,
  isForwardingConfigured: () => true,
}));

import { GET } from '@/app/api/backend/[...path]/route';

function request(): Request {
  return new Request('http://localhost/api/backend/health', {
    headers: { 'x-vercel-oidc-token': 'oidc-token' },
  });
}

describe('GET /api/backend/[...path] log forwarding', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.reset();
  });

  it('returns the response before forwarding runs', async () => {
    const response = await GET(request(), { params: Promise.resolve({ path: ['health'] }) });

    expect(response.status).toBe(200);
    expect(mocks.after).toHaveBeenCalledTimes(1);
    expect(mocks.forwardBffLog).not.toHaveBeenCalled();
  });

  it('returns a task that stays pending until forwarding settles', async () => {
    await GET(request(), { params: Promise.resolve({ path: ['health'] }) });

    const task = mocks.takeTask();
    expect(task).toBeTypeOf('function');

    const result = task!();
    expect(result).toBeInstanceOf(Promise);

    let settled = false;
    void (result as Promise<unknown>).then(() => {
      settled = true;
    });

    await Promise.resolve();
    await Promise.resolve();
    expect(mocks.forwardBffLog).toHaveBeenCalledTimes(1);
    expect(settled).toBe(false);

    mocks.releaseForward();
    await result;
    expect(settled).toBe(true);
  });
});
