import 'server-only';

import { getSessionService } from '@/lib/auth/session-factory';
import {
  mapForgotPasswordError,
  parseForgotPasswordPayload,
} from '@/lib/auth/forgot-password';
import { jsonError, readJsonBody } from '@/lib/auth/route-body';
import { messages } from '@/lib/messages';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(request: Request): Promise<Response> {
  const body = await readJsonBody(request);
  if (!body.ok) {
    return body.response;
  }

  const parsed = parseForgotPasswordPayload(body.payload);
  if (!parsed) {
    return jsonError('invalid_request', 400);
  }

  try {
    await getSessionService().forgotPassword(parsed.email);
  } catch (error) {
    const failure = mapForgotPasswordError(error);
    // An unknown address and an outage are told apart by the provider, not by
    // the address, so this still leaks nothing about account existence.
    if (failure.code === 'temporarily_unavailable') {
      return jsonError(failure.code, failure.status);
    }
  }

  // Always the same answer, registered address or not: no account enumeration.
  return Response.json(
    { success: true, message: messages.signIn.forgotPasswordCodeSentApi },
    { status: 200, headers: { 'Cache-Control': 'no-store' } },
  );
}
