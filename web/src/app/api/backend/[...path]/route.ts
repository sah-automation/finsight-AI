import 'server-only';

import { after } from 'next/server';

import { clearSessionCookie, readSessionId } from '@/lib/auth/cookies';
import { getSessionService } from '@/lib/auth/session-factory';
import { BackendUnavailableError, SessionExpiredError } from '@/lib/auth/types';
import { mockBackendResponse } from '@/lib/backend/mock-adapter';
import { proxyBackendRequest } from '@/lib/backend/proxy';
import { getServerConfig } from '@/lib/config/server-config';
import {
  backendEndpoint,
  buildBffLogRecord,
  emitBffLog,
  newRequestId,
} from '@/lib/logging/bff-logger';
import { forwardBffLog, isForwardingConfigured } from '@/lib/logging/otlp-forwarder';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

interface RouteContext {
  params: Promise<{ path: string[] }>;
}

interface LogSubject {
  userId?: string | null;
  companyId?: string | null;
  role?: string | null;
}

const NO_STORE = { 'Cache-Control': 'no-store' } as const;

function sessionError(error: string, status: number): Response {
  return Response.json({ error }, { status, headers: NO_STORE });
}

function scheduleForwarding(
  request: Request,
  record: ReturnType<typeof buildBffLogRecord>,
): void {
  const config = getServerConfig();
  const oidcToken = request.headers.get('x-vercel-oidc-token');
  if (!oidcToken || !isForwardingConfigured(config)) {
    return;
  }
  const logStream = config.webLogStream;
  const roleArn = config.effectiveWebLogRoleArn; // narrowed by isForwardingConfigured
  // The callback must return the forwarding promise: `after()` registers it
  // with `waitUntil`, and only a pending promise keeps the serverless
  // invocation alive long enough for the STS exchange and OTLP POST to finish.
  after(async () => {
    await forwardBffLog(
      record,
      {
        roleArn,
        logGroup: config.webLogGroup!,
        logStream,
        region: config.awsRegion,
      },
      oidcToken,
    );
  });
}

async function handle(request: Request, context: RouteContext): Promise<Response> {
  const startedAt = Date.now();
  const requestId = newRequestId();
  const { path } = await context.params;
  const endpoint = backendEndpoint(path);
  let subject: LogSubject = {};

  const finish = (response: Response): Response => {
    const record = buildBffLogRecord({
      requestId,
      userId: subject.userId,
      companyId: subject.companyId,
      role: subject.role,
      endpoint,
      statusCode: response.status,
      latencyMs: Date.now() - startedAt,
      cacheHit: response.headers.get('x-cache')?.toLowerCase() === 'hit',
    });
    emitBffLog(record);
    // Non-blocking OTLP forwarding to CloudWatch Logs (issue #396). Scheduled
    // via `after()` so it never delays or fails the response.
    scheduleForwarding(request, record);
    return response;
  };

  try {
    const config = getServerConfig();

    if (config.apiTarget === 'mock') {
      return finish(await mockBackendResponse(request, path));
    }

    const sessionId = await readSessionId(config);
    if (!sessionId) {
      return finish(sessionError('session_expired', 401));
    }

    let accessToken: string;
    let extraHeaders: Headers | undefined;
    try {
      const record = await getSessionService().resolve(sessionId);
      accessToken = record.accessToken;
      subject = { userId: record.userId, companyId: record.companyId, role: record.role };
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
        return finish(sessionError('session_expired', 401));
      }
      if (error instanceof BackendUnavailableError) {
        return finish(sessionError('temporarily_unavailable', 503));
      }
      throw error;
    }

    return finish(
      await proxyBackendRequest(request, path, {
        backendApiUrl: config.backendApiUrl,
        timeoutMs: config.backendRequestTimeoutMs,
        accessToken,
        extraHeaders,
      }),
    );
  } catch (error) {
    const record = buildBffLogRecord({
      requestId,
      userId: subject.userId,
      companyId: subject.companyId,
      role: subject.role,
      endpoint,
      statusCode: 500,
      latencyMs: Date.now() - startedAt,
    });
    emitBffLog(record);
    scheduleForwarding(request, record);
    throw error;
  }
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
