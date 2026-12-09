import type { ForgotPasswordErrorCode, SignInErrorCode } from '@/lib/messages';

/** Tokens issued by the identity provider for a signed-in session. */
export interface TokenSet {
  username: string;
  accessToken: string;
  idToken: string;
  refreshToken: string;
  accessTokenExpiresAt: number;
}

/** Outcome of a sign-in attempt: tokens, or a forced password change. */
export type SignInResult =
  | { kind: 'success'; tokens: TokenSet }
  | { kind: 'new_password_required'; username: string; session?: string };

/** Port for authenticating users and managing password-reset challenges. */
export interface IdentityProvider {
  /** Authenticate with email and password. */
  signIn(email: string, password: string): Promise<SignInResult>;
  /** Exchange a refresh token for a fresh token set. */
  refresh(refreshToken: string, username: string): Promise<TokenSet>;
  /** Complete a forced new-password challenge and return tokens. */
  completeNewPasswordChallenge(
    username: string,
    newPassword: string,
    session?: string,
  ): Promise<TokenSet>;
  /** Send a password-reset code to the given address. */
  forgotPassword(email: string): Promise<void>;
  /** Confirm a password reset using the emailed code. */
  confirmForgotPassword(username: string, code: string, newPassword: string): Promise<void>;
}

export class SignInError extends Error {
  readonly code: SignInErrorCode;

  constructor(code: SignInErrorCode) {
    super(code);
    this.name = 'SignInError';
    this.code = code;
  }
}

export class ForgotPasswordError extends Error {
  readonly code: ForgotPasswordErrorCode;

  constructor(code: ForgotPasswordErrorCode) {
    super(code);
    this.name = 'ForgotPasswordError';
    this.code = code;
  }
}

export class SessionExpiredError extends Error {
  constructor() {
    super('Session expired');
    this.name = 'SessionExpiredError';
  }
}

export class BackendUnavailableError extends Error {
  constructor(message = 'Backend unavailable') {
    super(message);
    this.name = 'BackendUnavailableError';
  }
}

/** Error raised when the backend rejects a session (401/403). */
export class SessionRejectedError extends Error {
  readonly status: number;

  constructor(status: number) {
    super('Session rejected by backend');
    this.name = 'SessionRejectedError';
    this.status = status;
  }
}
