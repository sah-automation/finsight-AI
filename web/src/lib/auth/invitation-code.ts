import 'server-only';

import type { ServerConfig } from '@/lib/config/server-config';

/**
 * Ask the backend to consume an invitation code for the signed-in user.
 *
 * The call is best-effort: a failure is logged and the sign-in still
 * succeeds, because the workspace access decision belongs to the backend.
 */
export async function validateInvitationCode(
  config: ServerConfig,
  invitationCode: string,
  accessToken: string,
): Promise<void> {
  try {
    const response = await fetch(`${config.backendApiUrl}/auth/validate-invitation`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ invitation_code: invitationCode }),
      cache: 'no-store',
    });
    if (!response.ok) {
      console.error({ endpoint: '/auth/validate-invitation', status_code: response.status });
    }
  } catch {
    console.error({ endpoint: '/auth/validate-invitation', status_code: 502 });
  }
}
