import 'server-only';

import { writeSessionCookie } from '@/lib/auth/cookies';
import { getSessionService } from '@/lib/auth/session-factory';
import { getServerConfig } from '@/lib/config/server-config';
import { validateInvitationCode } from '@/lib/auth/invitation-code';
import {
  mapSignInError,
  parseSignInCredentials,
  signInWithService,
} from '@/lib/auth/sign-in';
import { jsonError, readJsonBody } from '@/lib/auth/route-body';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  if (!body.ok) {
    return body.response;
  }

  const credentials = parseSignInCredentials(body.payload);
  if (!credentials) {
    return jsonError('invalid_request', 400);
  }

  const config = getServerConfig();
  try {
    const outcome = await signInWithService(getSessionService(), credentials);

    if (outcome.kind === 'new_password_required') {
      return Response.json(
        { passwordResetRequired: true, username: outcome.username, session: outcome.session },
        { status: 200, headers: { 'Cache-Control': 'no-store' } },
      );
    }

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
