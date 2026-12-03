import 'server-only';

import {
  mockChart,
  mockCurrentUser,
  mockDashboardLayout,
  mockDocuments,
  mockFingerprints,
  mockHealth,
  mockKpis,
} from '@/lib/backend/mock-fixtures';

/**
 * Narrow preview-only backend replacement.
 *
 * When `PREVIEW_API_TARGET=mock` the BFF never contacts the production API.
 * Only the endpoints the dashboard, documents, charts and shell need are
 * answered, each with the deterministic fixtures in `mock-fixtures.ts`. An
 * unknown path returns a 404 envelope; there is no catch-all proxy fallback.
 */

const NO_STORE = { 'Cache-Control': 'no-store' } as const;
const CURRENT_USER_PATHS = new Set(['me', 'current-user', 'current_user', 'whoami', 'auth/me']);

function json(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: NO_STORE });
}

function notFound(segments: readonly string[]): Response {
  return json(
    {
      error: 'not_found',
      detail: `mock backend has no canned response for /${segments.join('/')}`,
    },
    404,
  );
}

async function documentsAction(request: Request): Promise<string> {
  if (request.method !== 'POST') {
    return 'list';
  }
  try {
    const body = (await request.clone().json()) as unknown;
    if (body && typeof body === 'object') {
      const action = (body as { action?: unknown }).action;
      if (typeof action === 'string' && action.length > 0) {
        return action;
      }
    }
  } catch {
    // Fall through to the list action.
  }
  return 'list';
}

export async function mockBackendResponse(
  request: Request,
  segments: readonly string[],
): Promise<Response> {
  const method = request.method.toUpperCase();
  const joined = segments.join('/');

  if (method === 'GET' && (joined === 'health' || joined === 'ready')) {
    return json(mockHealth());
  }

  if (method === 'GET' && CURRENT_USER_PATHS.has(joined)) {
    return json(mockCurrentUser());
  }

  if (joined === 'documents' && (method === 'POST' || method === 'GET')) {
    return json(mockDocuments(await documentsAction(request)));
  }

  if (method === 'GET' && joined === 'kpis') {
    return json(mockKpis());
  }

  if (method === 'GET' && segments[0] === 'charts') {
    if (segments.length === 1) {
      return json({ charts: [mockChart('chart-revenue')] });
    }
    return json(mockChart(segments[1]!));
  }

  if (method === 'GET' && joined === 'dashboard/fingerprints') {
    return json(mockFingerprints());
  }

  if (joined === 'dashboard/layout' && (method === 'GET' || method === 'PUT')) {
    return json(mockDashboardLayout());
  }

  return notFound(segments);
}
