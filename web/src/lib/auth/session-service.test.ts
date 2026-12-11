import { describe, expect, it, vi } from 'vitest';

import type { CurrentUser } from '@/lib/auth/current-user';
import { SessionService } from '@/lib/auth/session-service';
import { MemorySessionStore } from '@/lib/auth/session-store';
import {
  BackendUnavailableError,
  SessionExpiredError,
  SessionRejectedError,
  SignInError,
  type IdentityProvider,
  type TokenSet,
} from '@/lib/auth/types';

const USER: CurrentUser = {
  company_id: 'company-1',
  company_name: 'Acme',
  company_display_name: 'Acme',
  role: 'executive_leadership',
  role_id: 'executive_leadership',
  role_name: 'Executive Leadership',
  permissions: ['read'],
  category_permissions: {},
};

function tokens(overrides: Partial<TokenSet> = {}): TokenSet {
  return {
    username: 'user@example.com',
    accessToken: 'access-1',
    idToken: 'id-1',
    refreshToken: 'refresh-1',
    accessTokenExpiresAt: 60_000,
    ...overrides,
  };
}

function provider(overrides: Partial<IdentityProvider> = {}): IdentityProvider {
  return {
    signIn: vi.fn(async () => ({ kind: 'success' as const, tokens: tokens() })),
    refresh: vi.fn(async () => tokens({ accessToken: 'access-2', refreshToken: 'refresh-2' })),
    completeNewPasswordChallenge: vi.fn(async () => tokens()),
    forgotPassword: vi.fn(async () => {}),
    confirmForgotPassword: vi.fn(async () => {}),
    ...overrides,
  };
}

function service(options: {
  now: number;
  identityProvider?: IdentityProvider;
  store?: MemorySessionStore;
}) {
  const now = () => options.now;
  const store = options.store ?? new MemorySessionStore(now);
  const currentUserClient = { fetch: vi.fn(async () => USER) };
  return {
    store,
    currentUserClient,
    service: new SessionService({
      store,
      identityProvider: options.identityProvider ?? provider(),
      currentUserClient,
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: now,
    }),
  };
}

describe('SessionService', () => {
  it('stores Cognito tokens server-side and returns only the session id', async () => {
    const { service: sessions, store } = service({ now: 1_000 });
    const signedIn = await sessions.signIn('user@example.com', 'secret');

    expect(signedIn.kind).toBe('signed_in');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    expect(signedIn.session.sessionId).toMatch(/^[A-Za-z0-9_-]{40,}$/);
    expect(signedIn.session.user).toEqual(USER);
    const record = await store.get(signedIn.session.sessionId);
    expect(record).toMatchObject({
      accessToken: 'access-1',
      idToken: 'id-1',
      refreshToken: 'refresh-1',
      createdAt: 1_000,
      expiresAt: 1_000 + 3_600_000,
    });
  });

  it('returns a new_password_required challenge without creating a session', async () => {
    const store = new MemorySessionStore(() => 1_000);
    const identityProvider = provider({
      signIn: vi.fn(async () => ({ kind: 'new_password_required' as const, username: 'user@example.com' })),
    });
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient: { fetch: vi.fn(async () => USER) },
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => 1_000,
    });

    const result = await sessions.signIn('user@example.com', 'temp-password');
    expect(result).toEqual({ kind: 'new_password_required', username: 'user@example.com' });
    // no session should be created
    expect(await store.get('any')).toBeNull();
  });

  it('completes a new password challenge and creates a session', async () => {
    const { service: sessions, store, currentUserClient } = service({
      now: 2_000,
      identityProvider: provider({
        completeNewPasswordChallenge: vi.fn(async () => tokens({ accessToken: 'access-new', refreshToken: 'refresh-new' })),
      }),
    });

    const signedIn = await sessions.completeNewPasswordChallenge('user@example.com', 'NewPass123!');

    expect(signedIn.sessionId).toMatch(/^[A-Za-z0-9_-]{40,}$/);
    expect(signedIn.user).toEqual(USER);
    expect(currentUserClient.fetch).toHaveBeenCalledWith('access-new');
    const record = await store.get(signedIn.sessionId);
    expect(record).toMatchObject({
      username: 'user@example.com',
      accessToken: 'access-new',
      refreshToken: 'refresh-new',
    });
  });

  it('asks the identity provider for a reset code without creating a session', async () => {
    const identityProvider = provider();
    const { service: sessions, store } = service({ now: 1_000, identityProvider });

    await sessions.forgotPassword('user@example.com');

    expect(identityProvider.forgotPassword).toHaveBeenCalledWith('user@example.com');
    expect(await store.get('any')).toBeNull();
  });

  it('confirms a reset code with the identity provider without creating a session', async () => {
    const identityProvider = provider();
    const { service: sessions, store } = service({ now: 1_000, identityProvider });

    await sessions.confirmForgotPassword('user@example.com', '123456', 'NewPass123!');

    expect(identityProvider.confirmForgotPassword).toHaveBeenCalledWith(
      'user@example.com',
      '123456',
      'NewPass123!',
    );
    expect(await store.get('any')).toBeNull();
  });

  it('returns the stored record while the access token is fresh', async () => {
    const identityProvider = provider({
      signIn: async () => ({ kind: 'success' as const, tokens: tokens({ accessTokenExpiresAt: 600_000 }) }),
    });
    const { service: sessions } = service({ now: 0, identityProvider });
    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    const record = await sessions.resolve(signedIn.session.sessionId);
    expect(record.accessToken).toBe('access-1');
    expect(identityProvider.refresh).not.toHaveBeenCalled();
  });

  it('refreshes tokens shortly before access-token expiry', async () => {
    const identityProvider = provider();
    let now = 1_000;
    const store = new MemorySessionStore(() => now);
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient: { fetch: async () => USER },
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => now,
    });

    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    now = 59_970;

    const record = await sessions.resolve(signedIn.session.sessionId);
    expect(identityProvider.refresh).toHaveBeenCalledWith('refresh-1', 'user@example.com');
    expect(record.accessToken).toBe('access-2');
    expect(record.refreshToken).toBe('refresh-2');
        expect((await store.get(signedIn.session.sessionId))?.accessToken).toBe('access-2');
  });

  it('deletes and rejects expired sessions', async () => {
    const { service: sessions, store } = service({ now: 1_000 });
    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');

    const later = new SessionService({
      store,
      identityProvider: provider(),
      currentUserClient: { fetch: async () => USER },
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => 1_000 + 3_600_000,
    });

    await expect(later.resolve(signedIn.session.sessionId)).rejects.toBeInstanceOf(
      SessionExpiredError,
    );
    expect(await store.get(signedIn.session.sessionId)).toBeNull();
  });

  it('deletes the session when refresh is rejected', async () => {
    let now = 1_000;
    const store = new MemorySessionStore(() => now);
    const identityProvider = provider({
      refresh: vi.fn(async () => {
        throw new SignInError('invalid_credentials');
      }),
    });
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient: { fetch: async () => USER },
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => now,
    });

    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    now = 59_970;

    await expect(sessions.resolve(signedIn.session.sessionId)).rejects.toBeInstanceOf(
      SessionExpiredError,
    );
    expect(await store.get(signedIn.session.sessionId)).toBeNull();
  });

  it('keeps the session when the identity provider is temporarily unavailable', async () => {
    let now = 1_000;
    const store = new MemorySessionStore(() => now);
    const identityProvider = provider({
      refresh: vi.fn(async () => {
        throw new SignInError('temporarily_unavailable');
      }),
    });
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient: { fetch: async () => USER },
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => now,
    });

    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    now = 59_970;

    await expect(sessions.resolve(signedIn.session.sessionId)).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
    expect(await store.get(signedIn.session.sessionId)).not.toBeNull();
  });

  it('ends the session when the backend rejects the current user', async () => {
    const identityProvider = provider({
      signIn: async () => ({ kind: 'success' as const, tokens: tokens({ accessTokenExpiresAt: 600_000 }) }),
    });
    const store = new MemorySessionStore(() => 0);
    const currentUserClient = { fetch: vi.fn(async () => USER) };
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient,
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => 0,
    });
    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');
    currentUserClient.fetch.mockRejectedValueOnce(new SessionRejectedError(403));

    await expect(sessions.currentUser(signedIn.session.sessionId)).rejects.toBeInstanceOf(
      SessionExpiredError,
    );
    expect(await store.get(signedIn.session.sessionId)).toBeNull();
  });

  it('fetches the current user with the session access token and signs out', async () => {
    const identityProvider = provider({
      signIn: async () => ({ kind: 'success' as const, tokens: tokens({ accessTokenExpiresAt: 600_000 }) }),
    });
    const { service: sessions, store, currentUserClient } = service({ now: 0, identityProvider });
    const signedIn = await sessions.signIn('user@example.com', 'secret');
    if (signedIn.kind !== 'signed_in') throw new Error('expected signed_in');

    expect(await sessions.currentUser(signedIn.session.sessionId)).toEqual(USER);
    expect(currentUserClient.fetch).toHaveBeenLastCalledWith('access-1');

    await sessions.signOut(signedIn.session.sessionId);
    expect(await store.get(signedIn.session.sessionId)).toBeNull();
  });

  it('propagates SessionRejectedError from current-user client without creating a session', async () => {
    const identityProvider = provider({
      signIn: async () => ({ kind: 'success' as const, tokens: tokens() }),
    });
    const store = new MemorySessionStore(() => 1_000);
    const currentUserClient = {
      fetch: vi.fn(async () => {
        throw new SessionRejectedError(403);
      }),
    };
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient,
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => 1_000,
    });

    await expect(sessions.signIn('user@example.com', 'secret')).rejects.toBeInstanceOf(
      SessionRejectedError,
    );
    // No session should be created
    expect(await store.get('any')).toBeNull();
  });

  it('propagates SessionRejectedError from current-user client during password reset without creating a session', async () => {
    const identityProvider = provider({
      completeNewPasswordChallenge: async () => tokens(),
    });
    const store = new MemorySessionStore(() => 1_000);
    const currentUserClient = {
      fetch: vi.fn(async () => {
        throw new SessionRejectedError(401);
      }),
    };
    const sessions = new SessionService({
      store,
      identityProvider,
      currentUserClient,
      ttlSeconds: 3_600,
      refreshAheadSeconds: 60,
      clock: () => 1_000,
    });

    await expect(
      sessions.completeNewPasswordChallenge('user@example.com', 'NewPass123!'),
    ).rejects.toBeInstanceOf(SessionRejectedError);
    // No session should be created
    expect(await store.get('any')).toBeNull();
  });
});
