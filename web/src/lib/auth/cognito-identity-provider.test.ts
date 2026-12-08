import { beforeEach, describe, expect, it, vi } from 'vitest';

const cognitoMocks = vi.hoisted(() => ({
  authenticateUser: vi.fn(),
  completeNewPasswordChallenge: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock('amazon-cognito-identity-js', () => ({
  AuthenticationDetails: class {},
  CognitoRefreshToken: class {},
  CognitoUser: class {
    authenticateUser = cognitoMocks.authenticateUser;
    completeNewPasswordChallenge = cognitoMocks.completeNewPasswordChallenge;
    refreshSession = cognitoMocks.refreshSession;
  },
  CognitoUserPool: class {},
}));

import { CognitoSrpIdentityProvider } from '@/lib/auth/cognito-identity-provider';
import { SignInError } from '@/lib/auth/types';

const CONFIG = { region: 'us-east-1', userPoolId: 'pool', clientId: 'client' };

describe('CognitoSrpIdentityProvider new-password challenge', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('completes the challenge and returns the tokens of the new session', async () => {
    cognitoMocks.completeNewPasswordChallenge.mockImplementation(
      (
        _newPassword: string,
        _attributes: unknown,
        callbacks: { onSuccess: (session: unknown) => void },
      ) => {
        callbacks.onSuccess({
          getAccessToken: () => ({ getJwtToken: () => 'access', getExpiration: () => 1_700_000_000 }),
          getIdToken: () => ({ getJwtToken: () => 'id' }),
          getRefreshToken: () => ({ getToken: () => 'refresh' }),
        });
      },
    );
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    const tokens = await provider.completeNewPasswordChallenge(
      'user@example.com',
      'NewPass123!',
      'session-token',
    );

    expect(tokens).toEqual({
      username: 'user@example.com',
      accessToken: 'access',
      idToken: 'id',
      refreshToken: 'refresh',
      accessTokenExpiresAt: 1_700_000_000_000,
    });
  });

  it('rejects a password the provider refuses', async () => {
    cognitoMocks.completeNewPasswordChallenge.mockImplementation(
      (
        _newPassword: string,
        _attributes: unknown,
        callbacks: { onFailure: (error: unknown) => void },
      ) => {
        callbacks.onFailure({ code: 'InvalidPasswordException' });
      },
    );
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    await expect(
      provider.completeNewPasswordChallenge('user@example.com', 'weak', 'session-token'),
    ).rejects.toBeInstanceOf(SignInError);
  });
});
