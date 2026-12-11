import { describe, expect, it, vi } from 'vitest';

const headersMock = vi.fn();
vi.mock('next/headers', () => ({ headers: () => headersMock() }));

const { MemorySessionStore } = await import('@/lib/auth/session-store');
const { createSessionService } = await import('@/lib/auth/session-factory');
const { parseServerConfig } = await import('@/lib/config/server-config');
const { MOCK_COMPANY_ID } = await import('@/lib/backend/mock-fixtures');

function previewConfig() {
  return parseServerConfig({
    NODE_ENV: 'production',
    VERCEL_ENV: 'preview',
    PREVIEW_API_TARGET: 'mock',
    SESSION_STORE: 'memory',
  } as unknown as NodeJS.ProcessEnv);
}

describe('preview session factory', () => {
  it('signs in with the preview identity and returns synthetic company data', async () => {
    const service = createSessionService(previewConfig(), {
      store: new MemorySessionStore(),
    });

    const signedIn = await service.signIn('admin@testcompany.com', 'YourPassword123!');

    expect(signedIn.kind).toBe('signed_in');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    expect(signedIn.session.user.company_id).toBe(MOCK_COMPANY_ID);
    expect(signedIn.session.user.company_name).toBe('Preview Company');
    expect(signedIn.session.record.companyId).toBe(MOCK_COMPANY_ID);
  });

  it('does not call Cognito or the production API when the target is mock', async () => {
    const config = previewConfig();
    expect(config.apiTarget).toBe('mock');
    expect(config.backendApiUrl).toBe('');
    expect(config.cognitoRegion).toBe('');

    const service = createSessionService(config, { store: new MemorySessionStore() });
    await expect(service.signIn('user@testcompany.com', 'password123')).resolves.toBeTruthy();
  });

  it('runs the forgot-password flow against the preview identity', async () => {
    const service = createSessionService(previewConfig(), {
      store: new MemorySessionStore(),
    });

    await service.forgotPassword('admin@testcompany.com');
    await service.confirmForgotPassword('admin@testcompany.com', '123456', 'NewPass123!');

    const signedIn = await service.signIn('admin@testcompany.com', 'NewPass123!');
    expect(signedIn.kind).toBe('signed_in');
  });
});

describe('production session factory', () => {
  function dynamoConfig() {
    return parseServerConfig({
      NODE_ENV: 'production',
      BACKEND_API_URL: 'https://api.example.com',
      COGNITO_REGION: 'us-east-1',
      COGNITO_USER_POOL_ID: 'us-east-1_test',
      COGNITO_CLIENT_ID: 'client-id',
      SESSION_STORE: 'dynamodb',
      SESSION_TABLE_NAME: 'finsight-prod-sessions',
      WEB_SESSION_ROLE_ARN: 'arn:aws:iam::069632763967:role/finsight-prod-web-runtime',
    } as unknown as NodeJS.ProcessEnv);
  }

  it('assumes the web runtime role before touching the session table', async () => {
    // No OIDC token means the store cannot sign DynamoDB calls. The failure has
    // to name the missing token instead of silently using ambient credentials.
    headersMock.mockResolvedValue({ get: () => null });

    const service = createSessionService(dynamoConfig());

    await expect(service.resolve('opaque-session-id')).rejects.toThrow(/x-vercel-oidc-token/);
  });
});
