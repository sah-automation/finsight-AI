import 'server-only';

import { writeSessionCookie } from '@/lib/auth/cookies';
import { getSessionService } from '@/lib/auth/session-factory';
import { getServerConfig } from '@/lib/config/server-config';
import { validateInvitationCode } from '@/lib/auth/invitation-code';
import {
  completePasswordResetWithService,
  mapSignInError,
  parseCompletePasswordResetPayload,
} from '@/lib/auth/sign-in';
import { jsonError, readJsonBody } from '@/lib/auth/route-body';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  if (!body.ok) {
    return body.response;
  }

  const parsed = parseCompletePasswordResetPayload(body.payload);
  if (!parsed) {
    return jsonError('invalid_request', 400);
  }

  const config = getServerConfig();
  try {
    const outcome = await completePasswordResetWithService(getSessionService(), parsed);
    await writeSessionCookie(config, outcome.sessionId);

    if (parsed.invitation_code) {
      const sessionRecord = await getSessionService().resolve(outcome.sessionId);
      validateInvitationCode(config, parsed.invitation_code, sessionRecord.accessToken);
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
