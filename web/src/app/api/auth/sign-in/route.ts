import 'server-only';

import { writeSessionCookie } from '@/lib/auth/cookies';
import { getSessionService } from '@/lib/auth/session-factory';
import { getServerConfig } from '@/lib/config/server-config';
import {
  mapSignInError,
  parseSignInCredentials,
  signInWithService,
} from '@/lib/auth/sign-in';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

const MAX_BODY_BYTES = 8_192;

function jsonError(code: string, status: number): Response {
  return Response.json(
    { error: code },
    { status, headers: { 'Cache-Control': 'no-store' } },
  );
}

async function validateInvitationCode(
  config: ReturnType<typeof getServerConfig>,
  invitationCode: string,
  accessToken: string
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
    // Backend unreachable; report it as a gateway failure for the BFF.
    console.error({ endpoint: '/auth/validate-invitation', status_code: 502 });
  }
}

export async function POST(request: Request): Promise<Response> {
  const contentLength = Number(request.headers.get('content-length') ?? '0');
  if (Number.isFinite(contentLength) && contentLength > MAX_BODY_BYTES) {
    return jsonError('invalid_request', 400);
  }

  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return jsonError('invalid_request', 400);
  }

  const credentials = parseSignInCredentials(payload);
  if (!credentials) {
    return jsonError('invalid_request', 400);
  }

  const config = getServerConfig();
  try {
    const outcome = await signInWithService(getSessionService(), credentials);
    await writeSessionCookie(config, outcome.sessionId);

    // If invitation code was provided, validate it asynchronously
    if (credentials.invitation_code) {
      // Get the session to extract access token
      const sessionRecord = await getSessionService().resolve(outcome.sessionId);
      // Fire and forget - don't block the sign-in response
      validateInvitationCode(config, credentials.invitation_code, sessionRecord.accessToken);
    }

    return Response.json(
      { redirectTo: outcome.redirectTo },
      { status: 200, headers: { 'Cache-Control': 'no-store' } },
    );
  } catch (error) {
    const failure = mapSignInError(error);
    return jsonError(failure.code, failure.status);
  }
}
