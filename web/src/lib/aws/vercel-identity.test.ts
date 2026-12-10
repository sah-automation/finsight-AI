import 'server-only';

import { beforeEach, describe, expect, it, vi } from 'vitest';

const headersMock = vi.fn();
vi.mock('next/headers', () => ({ headers: () => headersMock() }));

const assumeRoleWithWebIdentity = vi.fn();
vi.mock('@/lib/aws/sts', () => ({ assumeRoleWithWebIdentity }));

const { createVercelIdentityCredentialSource, resetVercelIdentityCacheForTests } = await import(
  '@/lib/aws/vercel-identity'
);

function requestWith(token: string | null) {
  const store = new Map<string, string>();
  if (token) store.set('x-vercel-oidc-token', token);
  return { get: (name: string) => store.get(name) ?? null };
}

function stsCredentials(accessKeyId: string, minutes = 15) {
  return {
    accessKeyId,
    secretAccessKey: 'secret', // pragma: allowlist secret
    sessionToken: 'token',
    expiration: new Date(Date.now() + minutes * 60_000),
  };
}

describe('Vercel identity credentials', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetVercelIdentityCacheForTests();
  });

  it('exchanges the request OIDC token for role credentials', async () => {
    headersMock.mockResolvedValue(requestWith('oidc-token'));
    assumeRoleWithWebIdentity.mockResolvedValue(stsCredentials('AKIA-1'));

    const source = createVercelIdentityCredentialSource('arn:aws:iam::1:role/web', 'us-east-1');
    const credentials = await source();

    expect(credentials.accessKeyId).toBe('AKIA-1');
    expect(assumeRoleWithWebIdentity).toHaveBeenCalledWith(
      'oidc-token',
      'arn:aws:iam::1:role/web',
      'us-east-1',
    );
  });

  it('reuses cached credentials for the same token', async () => {
    headersMock.mockResolvedValue(requestWith('oidc-token'));
    assumeRoleWithWebIdentity.mockResolvedValue(stsCredentials('AKIA-1'));

    const source = createVercelIdentityCredentialSource('arn:aws:iam::1:role/web', 'us-east-1');
    await source();
    await source();

    expect(assumeRoleWithWebIdentity).toHaveBeenCalledTimes(1);
  });

  it('re-exchanges when the request carries a different token', async () => {
    assumeRoleWithWebIdentity
      .mockResolvedValueOnce(stsCredentials('AKIA-1'))
      .mockResolvedValueOnce(stsCredentials('AKIA-2'));

    const source = createVercelIdentityCredentialSource('arn:aws:iam::1:role/web', 'us-east-1');

    headersMock.mockResolvedValue(requestWith('token-a'));
    await source();
    headersMock.mockResolvedValue(requestWith('token-b'));
    await source();

    expect(assumeRoleWithWebIdentity).toHaveBeenCalledTimes(2);
  });

  it('re-exchanges cached credentials that are about to expire', async () => {
    assumeRoleWithWebIdentity
      .mockResolvedValueOnce(stsCredentials('AKIA-1', 0.05))
      .mockResolvedValueOnce(stsCredentials('AKIA-2'));

    const source = createVercelIdentityCredentialSource('arn:aws:iam::1:role/web', 'us-east-1');

    headersMock.mockResolvedValue(requestWith('token-a'));
    await source();
    await source();

    expect(assumeRoleWithWebIdentity).toHaveBeenCalledTimes(2);
  });

  it('fails loudly when the request carries no OIDC token', async () => {
    headersMock.mockResolvedValue(requestWith(null));

    const source = createVercelIdentityCredentialSource('arn:aws:iam::1:role/web', 'us-east-1');

    await expect(source()).rejects.toThrow(/x-vercel-oidc-token/);
    expect(assumeRoleWithWebIdentity).not.toHaveBeenCalled();
  });

  it('does not cache a failed exchange', async () => {
    headersMock.mockResolvedValue(requestWith('oidc-token'));
    assumeRoleWithWebIdentity
      .mockRejectedValueOnce(new Error('STS AssumeRoleWithWebIdentity failed: 403'))
      .mockResolvedValueOnce(stsCredentials('AKIA-1'));

    const source = createVercelIdentityCredentialSource('arn:aws:iam::1:role/web', 'us-east-1');

    await expect(source()).rejects.toThrow(/403/);
    await expect(source()).resolves.toMatchObject({ accessKeyId: 'AKIA-1' });
    expect(assumeRoleWithWebIdentity).toHaveBeenCalledTimes(2);
  });
});
