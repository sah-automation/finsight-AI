import { describe, expect, it } from 'vitest';

import { MockIdentityProvider } from '@/lib/auth/mock-identity-provider';
import { ForgotPasswordError } from '@/lib/auth/types';

describe('MockIdentityProvider forgot-password flow', () => {
  it('accepts a reset request for a known address', async () => {
    const provider = new MockIdentityProvider();

    await expect(provider.forgotPassword('admin@testcompany.com')).resolves.toBeUndefined();
  });

  it('accepts a reset request for an unknown address without revealing it', async () => {
    const provider = new MockIdentityProvider();

    await expect(provider.forgotPassword('nobody@example.com')).resolves.toBeUndefined();
  });

  it('resets the password with the emailed code', async () => {
    const provider = new MockIdentityProvider();
    await provider.forgotPassword('admin@testcompany.com');

    await provider.confirmForgotPassword('admin@testcompany.com', '123456', 'NewPass123!');

    const signedIn = await provider.signIn('admin@testcompany.com', 'NewPass123!');
    expect(signedIn.kind).toBe('success');
  });

  it('rejects a wrong code', async () => {
    const provider = new MockIdentityProvider();
    await provider.forgotPassword('admin@testcompany.com');

    await expect(
      provider.confirmForgotPassword('admin@testcompany.com', '000000', 'NewPass123!'),
    ).rejects.toBeInstanceOf(ForgotPasswordError);
  });

  it('rejects a reset for an address that never asked for a code', async () => {
    const provider = new MockIdentityProvider();

    await expect(
      provider.confirmForgotPassword('nobody@example.com', '123456', 'NewPass123!'),
    ).rejects.toBeInstanceOf(ForgotPasswordError);
  });

  it('rejects a password that is too short', async () => {
    const provider = new MockIdentityProvider();
    await provider.forgotPassword('admin@testcompany.com');

    await expect(
      provider.confirmForgotPassword('admin@testcompany.com', '123456', 'short'),
    ).rejects.toBeInstanceOf(ForgotPasswordError);
  });
});
