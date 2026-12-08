import 'server-only';

import { getSessionService } from '@/lib/auth/session-factory';
import {
  mapForgotPasswordError,
  parseConfirmForgotPasswordPayload,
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

  const parsed = parseConfirmForgotPasswordPayload(body.payload);
  if (!parsed) {
    return jsonError('invalid_request', 400);
  }

  try {
    await getSessionService().confirmForgotPassword(
      parsed.username,
      parsed.code,
      parsed.newPassword,
    );
    return Response.json(
      { success: true, message: messages.signIn.forgotPasswordResetDone, redirectTo: '/sign-in' },
      { status: 200, headers: { 'Cache-Control': 'no-store' } },
    );
  } catch (error) {
    const failure = mapForgotPasswordError(error);
    return jsonError(failure.code, failure.status);
  }
}
