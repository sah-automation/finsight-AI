import 'server-only';

import { clearSessionCookie, readSessionId } from '@/lib/auth/cookies';
import { getSessionService } from '@/lib/auth/session-factory';
import { BackendUnavailableError, SessionExpiredError } from '@/lib/auth/types';
import { proxyBackendRequest } from '@/lib/backend/proxy';
import { getServerConfig } from '@/lib/config/server-config';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

interface RouteContext {
  params: Promise<{ path: string[] }>;
}

const NO_STORE = { 'Cache-Control': 'no-store' } as const;

function sessionError(error: string, status: number): Response {
  return Response.json({ error }, { status, headers: NO_STORE });
}

async function handle(request: Request, context: RouteContext): Promise<Response> {
  const config = getServerConfig();
  const sessionId = await readSessionId(config);
  if (!sessionId) {
    return sessionError('session_expired', 401);
  }

  let accessToken: string;
  let extraHeaders: Headers | undefined;
  try {
    const record = await getSessionService().resolve(sessionId);
    accessToken = record.accessToken;
    // Forward the caller's identity to the backend so authenticated endpoints
    // can resolve company_id / user_id / role without validating the token.
    extraHeaders = new Headers();
    if (record.companyId) {
      extraHeaders.set('x-company-id', record.companyId);
    }
    if (record.userId) {
      extraHeaders.set('x-user-id', record.userId);
    }
    if (record.role) {
      extraHeaders.set('x-role', record.role);
    }
  } catch (error) {
    if (error instanceof SessionExpiredError) {
      await clearSessionCookie(config);
      return sessionError('session_expired', 401);
    }
    if (error instanceof BackendUnavailableError) {
      return sessionError('temporarily_unavailable', 503);
    }
    throw error;
  }

  const { path } = await context.params;
  return proxyBackendRequest(request, path, {
    backendApiUrl: config.backendApiUrl,
    timeoutMs: config.backendRequestTimeoutMs,
    accessToken,
    extraHeaders,
  });
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
