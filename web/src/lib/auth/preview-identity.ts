import 'server-only';

import { mockCurrentUser } from '@/lib/backend/mock-fixtures';
import type { CurrentUser, CurrentUserClient } from '@/lib/auth/current-user';
import { MockIdentityProvider } from '@/lib/auth/mock-identity-provider';

/**
 * Preview-only identity wiring for the mock BFF target.
 *
 * A production build may never select `PREVIEW_API_TARGET=mock` (see
 * `next.config.mjs`), so these collaborators only run in a Vercel preview.
 * They return the same synthetic "Preview Company" identity as the BFF mock
 * adapter and never read production credentials or tenant data.
 */
export class PreviewCurrentUserClient implements CurrentUserClient {
  async fetch(): Promise<CurrentUser> {
    return mockCurrentUser() as unknown as CurrentUser;
  }
}

export function createPreviewIdentityProvider(): MockIdentityProvider {
  // The development singleton refuses to construct in production; a preview
  // deployment is production-mode, so construct the preview provider directly.
  return new MockIdentityProvider();
}
