import 'server-only';

import { ForgotPasswordError, SignInError, type IdentityProvider, type SignInResult, type TokenSet } from '@/lib/auth/types';

/** A local identity: credentials, permissions and any pending password reset. */
interface MockUser {
  password: string;
  permissions: string[];
  newPasswordRequired?: boolean;
  resetCode?: string;
}

/** The fixed code the mock provider accepts so local flows can be walked through. */
const MOCK_RESET_CODE = '123456';

/**
 * Mock identity provider for local development.
 * Accepts any email/password and returns fake tokens.
 * ONLY use in development - never in production.
 */
export class MockIdentityProvider implements IdentityProvider {
  private readonly users = new Map<string, MockUser>();

  constructor() {
    // Pre-seed a test user
    this.users.set('admin@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['company_admin'],
    });
    this.users.set('user@testcompany.com', {
      password: 'password123',  // pragma: allowlist secret
      permissions: ['finance_manager'],
    });
    // A dedicated identity for the forgot-password walk: resetting its
    // password must not disturb the passwords the other local flows use.
    this.users.set('reset@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['finance_manager'],
    });
    // The only local identity holding `manage_users` and `view_audit_log`,
    // so the Users and Audit log panes can be opened and reviewed at
    // localhost. Cost view is executive-only (not company_admin).
    this.users.set('companyadmin@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['company_admin'],
    });
    // No capabilities at all: signs in, then lands on a forbidden URL so the
    // access-denied screen can be seen (and snapshotted) locally.
    this.users.set('restricted@testcompany.com', {
      password: 'password123',  // pragma: allowlist secret
      permissions: [],
    });
    // Capability-split identities used by the Settings e2e guard: each holds
    // exactly one of the two administrative Settings capabilities.
    this.users.set('auditor@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['audit_compliance'],
    });
    this.users.set('manager@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['company_admin'],
    });
    // Simulates a newly onboarded company admin who must change a temporary password.
    this.users.set('newadmin@testcompany.com', {
      password: 'TempPassword123!',  // pragma: allowlist secret
      permissions: ['company_admin'],
      newPasswordRequired: true,
    });
  }

  /** Add a local user (development and tests only). */
  addUser(email: string, password: string, permissions: string[] = []): void {
    this.users.set(email.toLowerCase(), { password, permissions });
  }

  async signIn(email: string, password: string): Promise<SignInResult> {
    const normalizedEmail = email.toLowerCase().trim();
    const user = this.users.get(normalizedEmail);

    if (!user || user.password !== password) {
      throw new SignInError('invalid_credentials');
    }

    if (user.newPasswordRequired) {
      return { kind: 'new_password_required', username: normalizedEmail };
    }

    const now = Date.now();
    return {
      kind: 'success',
      tokens: {
        username: normalizedEmail,
        accessToken: `mock-access-token-${normalizedEmail}-${now}`,
        idToken: `mock-id-token-${normalizedEmail}-${now}`,
        refreshToken: `mock-refresh-token-${normalizedEmail}-${now}`,
        accessTokenExpiresAt: now + 24 * 60 * 60 * 1000, // 24 hours
      },
    };
  }

  /** Complete the forced new-password challenge for a mock user. */
  async completeNewPasswordChallenge(
    username: string,
    newPassword: string,
    session?: string,
  ): Promise<TokenSet> {
    void session;
    const normalizedEmail = username.toLowerCase().trim();
    const user = this.users.get(normalizedEmail);
    if (!user || !user.newPasswordRequired) {
      throw new SignInError('invalid_request');
    }
    if (!newPassword || newPassword.length < 8) {
      throw new SignInError('invalid_request');
    }
    // Clear the challenge and update password.
    user.newPasswordRequired = false;
    user.password = newPassword;
    const now = Date.now();
    return {
      username: normalizedEmail,
      accessToken: `mock-access-token-${normalizedEmail}-${now}`,
      idToken: `mock-id-token-${normalizedEmail}-${now}`,
      refreshToken: `mock-refresh-token-${normalizedEmail}-${now}`,
      accessTokenExpiresAt: now + 24 * 60 * 60 * 1000,
    };
  }

  /** Issue a fresh mock token set. */
  async refresh(_refreshToken: string, username: string): Promise<TokenSet> {
    void _refreshToken;
    const normalizedEmail = username.toLowerCase().trim();
    const user = this.users.get(normalizedEmail);

    if (!user) {
      throw new SignInError('invalid_credentials');
    }

    const now = Date.now();
    return {
      username: normalizedEmail,
      accessToken: `mock-access-token-${normalizedEmail}-${now}`,
      idToken: `mock-id-token-${normalizedEmail}-${now}`,
      refreshToken: `mock-refresh-token-${normalizedEmail}-${now}`,
      accessTokenExpiresAt: now + 24 * 60 * 60 * 1000,
    };
  }

  /** Record a fixed reset code for a known address (unknown addresses are silent). */
  async forgotPassword(email: string): Promise<void> {
    const normalizedEmail = email.toLowerCase().trim();
    const user = this.users.get(normalizedEmail);
    // Anti-enumeration: an unknown address is not reported differently.
    if (user) {
      user.resetCode = MOCK_RESET_CODE;
    }
  }

  /** Confirm a reset when the fixed code matches the pending reset. */
  async confirmForgotPassword(username: string, code: string, newPassword: string): Promise<void> {
    const normalizedEmail = username.toLowerCase().trim();
    const user = this.users.get(normalizedEmail);
    if (!user?.resetCode || code !== user.resetCode) {
      // An unknown address and a wrong code look the same to the caller.
      throw new ForgotPasswordError('invalid_code');
    }
    if (!newPassword || newPassword.length < 8) {
      throw new ForgotPasswordError('password_policy_violation');
    }
    user.password = newPassword;
    user.newPasswordRequired = false;
    delete user.resetCode;
  }
}

/**
 * Singleton for development use.
 * In production, this should never be used.
 */
let devMockProvider: MockIdentityProvider | null = null;

export function getDevMockProvider(): MockIdentityProvider {
  if (process.env.NODE_ENV === 'production') {
    throw new Error('MockIdentityProvider must not be used in production');
  }
  devMockProvider ??= new MockIdentityProvider();
  return devMockProvider;
}

export function resetDevMockProviderForTests(): void {
  devMockProvider = null;
}
