import 'server-only';

import { SignInError, type IdentityProvider, type TokenSet } from '@/lib/auth/types';

/**
 * Mock identity provider for local development.
 * Accepts any email/password and returns fake tokens.
 * ONLY use in development - never in production.
 */
export class MockIdentityProvider implements IdentityProvider {
  private readonly users = new Map<string, { password: string; permissions: string[] }>();

  constructor() {
    // Pre-seed a test user
    this.users.set('admin@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['system_admin'],
    });
    this.users.set('user@testcompany.com', {
      password: 'password123',  // pragma: allowlist secret
      permissions: ['finance_manager'],
    });
    // The only local identity holding `manage_users`, `view_audit_log` and
    // `view_cost`, so the Users, Audit log and Cost view panes can be opened
    // and reviewed at localhost. Prototype role visibility (shell.js `can`)
    // hides those three panes from Corporate Finance & Planners, which is what
    // the two seeded identities above are.
    this.users.set('sysadmin@testcompany.com', {
      password: 'YourPassword123!',  // pragma: allowlist secret
      permissions: ['system_admin'],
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
      permissions: ['system_admin'],
    });
  }

  addUser(email: string, password: string, permissions: string[] = []): void {
    this.users.set(email.toLowerCase(), { password, permissions });
  }

  async signIn(email: string, password: string): Promise<TokenSet> {
    const normalizedEmail = email.toLowerCase().trim();
    const user = this.users.get(normalizedEmail);

    if (!user || user.password !== password) {
      throw new SignInError('invalid_credentials');
    }

    const now = Date.now();
    return {
      username: normalizedEmail,
      accessToken: `mock-access-token-${normalizedEmail}-${now}`,
      idToken: `mock-id-token-${normalizedEmail}-${now}`,
      refreshToken: `mock-refresh-token-${normalizedEmail}-${now}`,
      accessTokenExpiresAt: now + 24 * 60 * 60 * 1000, // 24 hours
    };
  }

  async refresh(refreshToken: string, username: string): Promise<TokenSet> {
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
