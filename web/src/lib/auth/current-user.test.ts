import { describe, expect, it, vi } from 'vitest';

import { BackendCurrentUserClient } from '@/lib/auth/current-user';
import { BackendUnavailableError, SessionRejectedError } from '@/lib/auth/types';

const valid = {
  company_id: 'company-1',
  company_name: 'Acme',
  company_display_name: 'Acme',
  role: 'executive_leadership',
  role_id: 'executive_leadership',
  role_name: 'Executive Leadership',
  permissions: ['read'],
  category_permissions: { invoice: ['read'] },
};

function client(fetchImpl: typeof fetch) {
  return new BackendCurrentUserClient({
    backendApiUrl: 'https://api.example.com',
    timeoutMs: 1_000,
    fetchImpl,
  });
}

describe('BackendCurrentUserClient', () => {
  it('attaches the access token and validates the response', async () => {
    const fetchImpl = vi.fn(async () => Response.json(valid));
    const user = await client(fetchImpl as typeof fetch).fetch('access-token');

    expect(user).toMatchObject({ company_name: 'Acme', role_id: 'executive_leadership' });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('https://api.example.com/me');
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer access-token');
    expect(init.cache).toBe('no-store');
  });

  it('rejects incomplete current-user responses', async () => {
    const fetchImpl = vi.fn(async () => Response.json({ ...valid, company_name: '' }));
    await expect(client(fetchImpl as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });

  it('throws SessionRejectedError for 401 responses', async () => {
    const unauthorized = vi.fn(async () => new Response(null, { status: 401 }));
    await expect(client(unauthorized as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      SessionRejectedError,
    );
    await expect(client(unauthorized as typeof fetch).fetch('token')).rejects.toMatchObject({
      status: 401,
    });
  });

  it('throws SessionRejectedError for 403 responses', async () => {
    const forbidden = vi.fn(async () => new Response(null, { status: 403 }));
    await expect(client(forbidden as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      SessionRejectedError,
    );
    await expect(client(forbidden as typeof fetch).fetch('token')).rejects.toMatchObject({
      status: 403,
    });
  });

  it('throws BackendUnavailableError for 5xx responses', async () => {
    const serverError = vi.fn(async () => new Response(null, { status: 500 }));
    await expect(client(serverError as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );

    const badGateway = vi.fn(async () => new Response(null, { status: 502 }));
    await expect(client(badGateway as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });

  it('throws BackendUnavailableError for non-JSON responses', async () => {
    const html = vi.fn(async () => new Response('<html></html>', { status: 200 }));
    await expect(client(html as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });

  it('maps network failures to a backend unavailable error', async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError('network');
    });
    await expect(client(fetchImpl as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });

  it('throws BackendUnavailableError for 200 with incomplete fields (missing company_id)', async () => {
    const incomplete = vi.fn(async () => Response.json({ ...valid, company_id: '' }));
    await expect(client(incomplete as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });

  it('throws BackendUnavailableError for 200 with incomplete fields (missing role)', async () => {
    const incomplete = vi.fn(async () => Response.json({ ...valid, role: '' }));
    await expect(client(incomplete as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });

  it('throws BackendUnavailableError for timeout', async () => {
    const timeout = vi.fn(async () => {
      const error = new Error('Timeout') as Error & { name: 'TimeoutError' };
      error.name = 'TimeoutError';
      throw error;
    });
    await expect(client(timeout as typeof fetch).fetch('token')).rejects.toBeInstanceOf(
      BackendUnavailableError,
    );
  });
});
