import 'server-only';

import {
  AuthenticationDetails,
  CognitoRefreshToken,
  CognitoUser,
  CognitoUserPool,
  type CognitoUserSession,
  type ICognitoStorage,
} from 'amazon-cognito-identity-js';

import { mapCognitoError, mapForgotPasswordCognitoError } from '@/lib/auth/cognito-errors';
import { ForgotPasswordError, SignInError, type IdentityProvider, type SignInResult, type TokenSet } from '@/lib/auth/types';

interface CognitoProviderConfig {
  region: string;
  userPoolId: string;
  clientId: string;
}

function memoryStorage(): ICognitoStorage {
  const values = new Map<string, string>();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => {
      values.set(key, value);
    },
    removeItem: (key) => {
      values.delete(key);
    },
    clear: () => {
      values.clear();
    },
  };
}

function tokensFromSession(username: string, session: CognitoUserSession): TokenSet {
  return {
    username,
    accessToken: session.getAccessToken().getJwtToken(),
    idToken: session.getIdToken().getJwtToken(),
    refreshToken: session.getRefreshToken().getToken(),
    accessTokenExpiresAt: session.getAccessToken().getExpiration() * 1000,
  };
}

/**
 * Cognito embedded sign-in using USER_SRP_AUTH.
 *
 * The browser never runs this flow. It posts credentials to the BFF, which
 * keeps the resulting tokens in the server-side session only.
 */
export class CognitoSrpIdentityProvider implements IdentityProvider {
  private readonly config: CognitoProviderConfig;
  private readonly pendingNewPasswordChallenges = new Map<string, { user: CognitoUser; session?: string }>();

  constructor(config: CognitoProviderConfig) {
    this.config = config;
  }

  private pool(): CognitoUserPool {
    return new CognitoUserPool({
      UserPoolId: this.config.userPoolId,
      ClientId: this.config.clientId,
      Storage: memoryStorage(),
    });
  }

  /** Authenticate a user with the Cognito SRP flow. */
  async signIn(email: string, password: string): Promise<SignInResult> {
    const user = new CognitoUser({ Username: email, Pool: this.pool(), Storage: memoryStorage() });
    const details = new AuthenticationDetails({ Username: email, Password: password });
    const rejectUnsupported = (reject: (reason: unknown) => void) => () =>
      reject(new SignInError('temporarily_unavailable'));

    return new Promise<SignInResult>((resolve, reject) => {
      user.authenticateUser(details, {
        onSuccess: (session) => {
          this.pendingNewPasswordChallenges.delete(email);
          resolve({ kind: 'success', tokens: tokensFromSession(email, session) });
        },
        onFailure: (error: unknown) => {
          this.pendingNewPasswordChallenges.delete(email);
          reject(new SignInError(mapCognitoError(error)));
        },
        newPasswordRequired: () => {
          // Keep the CognitoUser and its session string for stateless follow-up.
          const session = (user as unknown as { Session?: string }).Session;
          this.pendingNewPasswordChallenges.set(email, { user, session });
          resolve({ kind: 'new_password_required', username: email, session });
        },
        mfaRequired: rejectUnsupported(reject),
        totpRequired: rejectUnsupported(reject),
        customChallenge: rejectUnsupported(reject),
        mfaSetup: rejectUnsupported(reject),
        selectMFAType: rejectUnsupported(reject),
      });
    });
  }

  private challengeUser(username: string, session?: string): CognitoUser {
    const pending = this.pendingNewPasswordChallenges.get(username);
    const challengeSession = session ?? pending?.session;
    if (pending?.user) {
      if (challengeSession && !(pending.user as unknown as { Session?: string }).Session) {
        (pending.user as unknown as { Session?: string }).Session = challengeSession;
      }
      return pending.user;
    }
    if (!challengeSession) {
      throw new SignInError('invalid_request');
    }
    const user = new CognitoUser({ Username: username, Pool: this.pool(), Storage: memoryStorage() });
    (user as unknown as { Session?: string }).Session = challengeSession;
    return user;
  }

  /** Complete a forced new-password challenge and return tokens. */
  async completeNewPasswordChallenge(
    username: string,
    newPassword: string,
    session?: string,
  ): Promise<TokenSet> {
    const user = this.challengeUser(username, session);
    const clear = () => this.pendingNewPasswordChallenges.delete(username);
    const rejectUnsupported = (reject: (reason: unknown) => void) => () => {
      clear();
      reject(new SignInError('temporarily_unavailable'));
    };

    return new Promise<TokenSet>((resolve, reject) => {
      user.completeNewPasswordChallenge(newPassword, {}, {
        onSuccess: (sessionResult) => {
          clear();
          resolve(tokensFromSession(username, sessionResult));
        },
        onFailure: (error: unknown) => {
          const code = mapCognitoError(error);
          if (code !== 'invalid_request') {
            clear();
          }
          reject(new SignInError(code));
        },
        mfaRequired: rejectUnsupported(reject),
        totpRequired: rejectUnsupported(reject),
        customChallenge: rejectUnsupported(reject),
        mfaSetup: rejectUnsupported(reject),
        selectMFAType: rejectUnsupported(reject),
      });
    });
  }

  /** Refresh an access token using the stored refresh token. */
  async refresh(refreshToken: string, username: string): Promise<TokenSet> {
    const pool = this.pool();
    const user = new CognitoUser({ Username: username, Pool: pool, Storage: memoryStorage() });

    return new Promise<TokenSet>((resolve, reject) => {
      user.refreshSession(
        new CognitoRefreshToken({ RefreshToken: refreshToken }),
        (error: unknown, session?: CognitoUserSession) => {
          if (error || !session) {
            reject(new SignInError(mapCognitoError(error)));
            return;
          }
          resolve(tokensFromSession(username, session));
        },
      );
    });
  }

  /** Start a password reset by emailing a verification code. */
  async forgotPassword(email: string): Promise<void> {
    const pool = this.pool();
    const user = new CognitoUser({ Username: email, Pool: pool, Storage: memoryStorage() });

    return new Promise<void>((resolve, reject) => {
      user.forgotPassword({
        onSuccess: () => resolve(),
        onFailure: (error: unknown) => {
          reject(new ForgotPasswordError(mapForgotPasswordCognitoError(error)));
        },
        inputVerificationCode: () => {
          // Cognito is requesting code entry; delivery succeeded.
          resolve();
        },
      });
    });
  }

  /** Confirm a password reset with the emailed code and a new password. */
  async confirmForgotPassword(username: string, code: string, newPassword: string): Promise<void> {
    const pool = this.pool();
    const user = new CognitoUser({ Username: username, Pool: pool, Storage: memoryStorage() });

    return new Promise<void>((resolve, reject) => {
      user.confirmPassword(code, newPassword, {
        onSuccess: () => resolve(),
        onFailure: (error: unknown) => {
          reject(new ForgotPasswordError(mapForgotPasswordCognitoError(error)));
        },
      });
    });
  }
}
