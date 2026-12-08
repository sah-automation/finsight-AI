import { beforeEach, describe, expect, it, vi } from 'vitest';

const cognitoMocks = vi.hoisted(() => ({
  authenticateUser: vi.fn(),
  completeNewPasswordChallenge: vi.fn(),
  confirmPassword: vi.fn(),
  forgotPassword: vi.fn(),
  refreshSession: vi.fn(),
}));

vi.mock('amazon-cognito-identity-js', () => ({
  AuthenticationDetails: class {},
  CognitoRefreshToken: class {},
  CognitoUser: class {
    authenticateUser = cognitoMocks.authenticateUser;
    completeNewPasswordChallenge = cognitoMocks.completeNewPasswordChallenge;
    confirmPassword = cognitoMocks.confirmPassword;
    forgotPassword = cognitoMocks.forgotPassword;
    refreshSession = cognitoMocks.refreshSession;
  },
  CognitoUserPool: class {},
}));

import { CognitoSrpIdentityProvider } from '@/lib/auth/cognito-identity-provider';
import { ForgotPasswordError } from '@/lib/auth/types';

const CONFIG = { region: 'us-east-1', userPoolId: 'pool', clientId: 'client' };

describe('CognitoSrpIdentityProvider forgot-password flow', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('resolves when Cognito accepts the reset request', async () => {
    cognitoMocks.forgotPassword.mockImplementation((callbacks: { onSuccess: () => void }) => {
      callbacks.onSuccess();
    });
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    await expect(provider.forgotPassword('user@example.com')).resolves.toBeUndefined();
    expect(cognitoMocks.forgotPassword).toHaveBeenCalledTimes(1);
  });

  it('maps a Cognito code failure to the approved code', async () => {
    cognitoMocks.forgotPassword.mockImplementation((callbacks: { onFailure: (error: unknown) => void }) => {
      callbacks.onFailure({ code: 'CodeMismatchException' });
    });
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    await expect(provider.forgotPassword('user@example.com')).rejects.toMatchObject({
      code: 'invalid_code',
    });
  });

  it('maps an expired code to the approved code', async () => {
    cognitoMocks.forgotPassword.mockImplementation((callbacks: { onFailure: (error: unknown) => void }) => {
      callbacks.onFailure({ code: 'ExpiredCodeException' });
    });
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    await expect(provider.forgotPassword('user@example.com')).rejects.toMatchObject({
      code: 'expired_code',
    });
  });

  it('maps a rejected password to the approved policy code', async () => {
    cognitoMocks.confirmPassword.mockImplementation(
      (
        _code: string,
        _newPassword: string,
        callbacks: { onFailure: (error: unknown) => void },
      ) => {
        callbacks.onFailure({ code: 'InvalidPasswordException' });
      },
    );
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    await expect(
      provider.confirmForgotPassword('user@example.com', '123456', 'short'),
    ).rejects.toBeInstanceOf(ForgotPasswordError);
    await expect(
      provider.confirmForgotPassword('user@example.com', '123456', 'short'),
    ).rejects.toMatchObject({ code: 'password_policy_violation' });
  });

  it('resolves when Cognito confirms the reset', async () => {
    cognitoMocks.confirmPassword.mockImplementation(
      (
        _code: string,
        _newPassword: string,
        callbacks: { onSuccess: () => void },
      ) => {
        callbacks.onSuccess();
      },
    );
    const provider = new CognitoSrpIdentityProvider(CONFIG);

    await expect(
      provider.confirmForgotPassword('user@example.com', '123456', 'NewPass123!'),
    ).resolves.toBeUndefined();
  });
});
