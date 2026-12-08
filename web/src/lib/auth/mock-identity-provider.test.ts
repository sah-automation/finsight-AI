import { describe, expect, it } from 'vitest';

import { MockIdentityProvider } from '@/lib/auth/mock-identity-provider';

describe('MockIdentityProvider new-password challenge', () => {
  it('reports that a temporary password must be changed', async () => {
    const provider = new MockIdentityProvider();

    const result = await provider.signIn('newadmin@testcompany.com', 'TempPassword123!');

    expect(result.kind).toBe('new_password_required');
  });

  it('signs the user in once the new password is set', async () => {
    const provider = new MockIdentityProvider();
    await provider.signIn('newadmin@testcompany.com', 'TempPassword123!');

    await provider.completeNewPasswordChallenge('newadmin@testcompany.com', 'NewPass123!');

    const result = await provider.signIn('newadmin@testcompany.com', 'NewPass123!');
    expect(result.kind).toBe('success');
  });
});
