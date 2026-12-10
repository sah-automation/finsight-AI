import { describe, expect, it } from 'vitest';

import { parseServerConfig, ServerConfigError } from '@/lib/config/server-config';

function env(overrides: Record<string, string> = {}): NodeJS.ProcessEnv {
  return {
    BACKEND_API_URL: 'https://api.example.com/',
    COGNITO_REGION: 'us-east-1',
    COGNITO_USER_POOL_ID: 'us-east-1_test',
    COGNITO_CLIENT_ID: 'client-id',
    ...overrides,
  } as unknown as NodeJS.ProcessEnv;
}

describe('server config', () => {
  it('parses the required settings and safe defaults', () => {
    const config = parseServerConfig(env());
    expect(config.backendApiUrl).toBe('https://api.example.com');
    expect(config.sessionStore).toBe('memory');
    expect(config.sessionCookieName).toBe('finsight_session');
    expect(config.sessionCookieSecure).toBe(true);
    expect(config.sessionTtlSeconds).toBe(7 * 24 * 60 * 60);
    expect(config.awsRegion).toBe('us-east-1');
  });

  it('never allows an insecure session cookie in production', () => {
    expect(() =>
      parseServerConfig(env({ NODE_ENV: 'production', SESSION_COOKIE_SECURE: 'false' })),
    ).toThrow(ServerConfigError);
  });

  it('requires a session table and a runtime role for the DynamoDB store', () => {
    expect(() => parseServerConfig(env({ SESSION_STORE: 'dynamodb' }))).toThrow(
      /SESSION_TABLE_NAME/,
    );

    const config = parseServerConfig(
      env({
        SESSION_STORE: 'dynamodb',
        SESSION_TABLE_NAME: 'finsight-sessions',
        WEB_SESSION_ROLE_ARN: 'arn:aws:iam::069632763967:role/finsight-prod-web-runtime',
      }),
    );
    expect(config.sessionTableName).toBe('finsight-sessions');
    expect(config.sessionRoleArn).toBe(
      'arn:aws:iam::069632763967:role/finsight-prod-web-runtime',
    );
  });

  it('refuses a DynamoDB session store without a Vercel-OIDC runtime role', () => {
    // The BFF has no long-lived AWS keys (ADR-0015): without the role ARN
    // every session write would fail at request time with an opaque 503.
    expect(() =>
      parseServerConfig(env({ SESSION_STORE: 'dynamodb', SESSION_TABLE_NAME: 'finsight-sessions' })),
    ).toThrow(/WEB_SESSION_ROLE_ARN/);
  });

  it('fails loudly on malformed values', () => {
    expect(() => parseServerConfig(env({ BACKEND_API_URL: 'not-a-url' }))).toThrow(
      /BACKEND_API_URL/,
    );
    expect(() => parseServerConfig(env({ BACKEND_REQUEST_TIMEOUT_MS: 'soon' }))).toThrow(
      /whole number/,
    );
    expect(() => parseServerConfig(env({ SESSION_COOKIE_SECURE: 'maybe' }))).toThrow(
      /true or false/,
    );
    expect(() => parseServerConfig(env({ SESSION_STORE: 'redis' }))).toThrow(
      /memory or dynamodb/,
    );
    expect(() => parseServerConfig(env({ COGNITO_CLIENT_ID: '' }))).toThrow(
      /COGNITO_CLIENT_ID/,
    );
    expect(() => parseServerConfig(env({ PREVIEW_API_TARGET: 'staging' }))).toThrow(
      /backend or mock/,
    );
  });

  it('defaults to the real backend target', () => {
    expect(parseServerConfig(env()).apiTarget).toBe('backend');
  });

  it('allows a mock preview without backend or Cognito configuration', () => {
    const config = parseServerConfig({
      NODE_ENV: 'production',
      VERCEL_ENV: 'preview',
      PREVIEW_API_TARGET: 'mock',
      SESSION_STORE: 'memory',
    } as unknown as NodeJS.ProcessEnv);

    expect(config.apiTarget).toBe('mock');
    expect(config.backendApiUrl).toBe('');
    expect(config.cognitoRegion).toBe('');
    expect(config.cognitoClientId).toBe('');
  });

  it('defaults a Vercel preview to the mock target', () => {
    const config = parseServerConfig({
      NODE_ENV: 'production',
      VERCEL_ENV: 'preview',
      SESSION_STORE: 'memory',
      SESSION_COOKIE_SECURE: 'true',
    } as unknown as NodeJS.ProcessEnv);

    expect(config.apiTarget).toBe('mock');
    expect(config.backendApiUrl).toBe('');
  });
});
