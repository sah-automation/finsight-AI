import 'server-only';

import { writeSessionCookie } from '@/lib/auth/cookies';
import { getSessionService } from '@/lib/auth/session-factory';
import { getServerConfig } from '@/lib/config/server-config';
import { validateInvitationCode } from '@/lib/auth/invitation-code';
import { BackendUnavailableError, SessionRejectedError } from '@/lib/auth/types';
import {
  mapSignInError,
  parseSignInCredentials,
  signInWithService,
} from '@/lib/auth/sign-in';
import { jsonError, readJsonBody } from '@/lib/auth/route-body';
import { buildBffLogRecord, emitBffLog, newRequestId } from '@/lib/logging/bff-logger';
import { HttpStatus } from '@/lib/auth/http-status';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  if (!body.ok) {
    return body.response;
  }

  const credentials = parseSignInCredentials(body.payload);
  if (!credentials) {
    return jsonError('invalid_request', HttpStatus.badRequest);
  }

  const config = getServerConfig();
  const requestId = newRequestId();
  try {
    const outcome = await signInWithService(getSessionService(), credentials);

    if (outcome.kind === 'new_password_required') {
      return Response.json(
        { passwordResetRequired: true, username: outcome.username, session: outcome.session },
        { status: HttpStatus.ok, headers: { 'Cache-Control': 'no-store' } },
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
      { status: HttpStatus.ok, headers: { 'Cache-Control': 'no-store' } },
    );
  } catch (error) {
    const failure = mapSignInError(error);
    if (error instanceof BackendUnavailableError) {
      // Backend unavailable: log at error level
      const record = buildBffLogRecord({
        requestId,
        endpoint: '/me',
        statusCode: HttpStatus.serviceUnavailable,
        latencyMs: 0,
      });
      emitBffLog(record);
    } else if (error instanceof SessionRejectedError) {
      // Session rejected: log at warning level
      // Note: already logged in session-service, but we log here for correlation with requestId
      const record = buildBffLogRecord({
        requestId,
        endpoint: '/me',
        statusCode: HttpStatus.forbidden,
        latencyMs: 0,
      });
      emitBffLog(record);
    }
    return jsonError(failure.code, failure.status);
  }
}
