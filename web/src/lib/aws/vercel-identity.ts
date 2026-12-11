import 'server-only';

import { headers } from 'next/headers';

import { assumeRoleWithWebIdentity, type StsCredentials } from '@/lib/aws/sts';

/** Vercel adds this header to every deployment request when OIDC is enabled. */
export const VERCEL_OIDC_HEADER = 'x-vercel-oidc-token';

/** Re-exchange cached credentials when they are this close to expiring. */
const EXPIRY_SKEW_MS = 60_000;
const MAX_CACHED_TOKENS = 16;

export type CredentialResolver = () => Promise<StsCredentials>;

const cache = new Map<string, StsCredentials>();

export function resetVercelIdentityCacheForTests(): void {
  cache.clear();
}

function pruneCache(now: number): void {
  for (const [token, credentials] of cache) {
    if (credentials.expiration.getTime() - now <= EXPIRY_SKEW_MS) {
      cache.delete(token);
    }
  }
  while (cache.size > MAX_CACHED_TOKENS) {
    const oldest = cache.keys().next();
    if (oldest.done) break;
    cache.delete(oldest.value);
  }
}

/**
 * Build a credential source that exchanges the request's ``x-vercel-oidc-token``
 * for the web runtime role's short-lived credentials.
 *
 * The token is per request, so the exchange result is cached by token until it
 * nears expiry: one STS call per request instead of one per DynamoDB operation.
 * Nothing falls back to ambient credentials — Vercel stores no AWS keys.
 */
export function createVercelIdentityCredentialSource(
  roleArn: string,
  region: string,
): CredentialResolver {
  return async (): Promise<StsCredentials> => {
    const token = (await headers()).get(VERCEL_OIDC_HEADER)?.trim();
    if (!token) {
      throw new Error(
        `Missing ${VERCEL_OIDC_HEADER}; cannot assume the web runtime role ${roleArn}`,
      );
    }

    const now = Date.now();
    const cached = cache.get(token);
    if (cached && cached.expiration.getTime() - now > EXPIRY_SKEW_MS) {
      return cached;
    }

    const credentials = await assumeRoleWithWebIdentity(token, roleArn, region);
    pruneCache(now);
    cache.set(token, credentials);
    return credentials;
  };
}
