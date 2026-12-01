import { describe, expect, it } from 'vitest';

import { MemorySessionStore } from '@/lib/auth/session-store';
import { createSessionService } from '@/lib/auth/session-factory';
import { parseServerConfig } from '@/lib/config/server-config';
import { MOCK_COMPANY_ID } from '@/lib/backend/mock-fixtures';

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

    expect(signedIn.user.company_id).toBe(MOCK_COMPANY_ID);
    expect(signedIn.user.company_name).toBe('Preview Company');
    expect(signedIn.record.companyId).toBe(MOCK_COMPANY_ID);
  });

  it('does not call Cognito or the production API when the target is mock', async () => {
    const config = previewConfig();
    expect(config.apiTarget).toBe('mock');
    expect(config.backendApiUrl).toBe('');
    expect(config.cognitoRegion).toBe('');

    const service = createSessionService(config, { store: new MemorySessionStore() });
    await expect(service.signIn('user@testcompany.com', 'password123')).resolves.toBeTruthy();
  });
});
