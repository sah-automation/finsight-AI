import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AskScreen } from '@/app/(app)/ask/ask-screen';
import { ChartsScreen } from '@/app/(app)/charts/charts-client';
import { DashboardScreen } from '@/app/(app)/dashboard/dashboard-client';
import DocumentsLibrary from '@/app/(app)/documents/documents-library';
import { SettingsScreen } from '@/app/(app)/settings/settings-client';
import { UploadForm } from '@/app/(app)/upload/upload-form';
import PermissionDeniedPage from '@/app/permission-denied/page';
import { SignInForm } from '@/app/sign-in/sign-in-form';

import { expectNoSeriousViolations } from './harness';

/**
 * `vitest-axe` at screen level (spec §5.5): every screen renders its loading,
 * empty and success states into the DOM, and each must clear the
 * serious/critical gate before the browser-level axe pass runs.
 */

const { pathname } = vi.hoisted(() => ({ pathname: { current: '/ask' } }));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => pathname.current,
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock('@/lib/api/events', () => ({
  streamAskQuestion: vi.fn(),
  fetchSourceViewer: vi.fn(),
  fetchOriginalDocument: vi.fn(),
  reportWrongSource: vi.fn(),
}));

const requireCurrentUser = vi.hoisted(() => vi.fn());

vi.mock('@/lib/auth/server-session', () => ({
  requireCurrentUser: () => requireCurrentUser(),
}));

/**
 * The settings panes read through the generated API client, which binds
 * `fetch` when the module loads — too late for a per-test stub. The fake
 * returns one valid payload per endpoint so every pane renders its ready
 * state instead of its error state.
 */
vi.mock('@/lib/api/client', () => {
  const ok = (data: unknown) =>
    Promise.resolve({ data, response: { status: 200, headers: new Headers() } });
  const GET = vi.fn((path: string) => {
    if (path === '/profile') {
      return ok({
        contract_version: 1,
        name: 'Asha Kapoor',
        email: 'asha@example.com',
        email_pending: false,
        company_name: 'Northwind Traders Ltd',
        role: 'Corporate Finance & Planners',
        photo_url: null,
      });
    }
    if (path === '/users') {
      return ok({
        contract_version: 1,
        items: [],
        seat_usage: 3,
        seat_limit: 5,
        role_limits: {},
        role_change_propagation_seconds: 60,
      });
    }
    if (path === '/audit-logs') {
      return ok({ contract_version: 1, items: [], next_cursor: null });
    }
    if (path === '/audit-logs/actions') {
      return ok({ actions: [] });
    }
    if (path.startsWith('/cost/summary')) {
      return ok({
        contract_version: 1,
        month: '2026-10',
        total_usd: '38.42',
        budget_usd: '50.00',
        budget_used_pct: 77,
        currency: 'USD',
        questions_answered: 4,
        documents_processed: 7,
        cost_per_question_usd: '0.480',
      });
    }
    if (path.startsWith('/cost/budget')) {
      return ok({
        contract_version: 1,
        month: '2026-10',
        monthly_budget_usd: '50.00',
        current_spend_usd: '38.42',
        remaining_usd: '11.58',
        percent_used: 77,
        is_over_budget: false,
        reconcile_tolerance_percent: 7,
        reconciliation: {
          estimated_total_usd: '38.42',
          provider_billed_usd: '40.00',
          gap_percent: 3.5,
          tolerance_percent: 7,
          within_tolerance: true,
        },
      });
    }
    if (path.startsWith('/cost/by-service') || path.startsWith('/cost/daily')) {
      return ok({ contract_version: 1, month: '2026-10', total_usd: '38.42', items: [] });
    }
    if (path.startsWith('/cost/by-model')) {
      return ok({ contract_version: 1, month: '2026-10', total_usd: '38.42', items: [] });
    }
    return ok({});
  });
  return {
    API_BASE_PATH: '/api/backend',
    api: {
      GET,
      POST: vi.fn(() => ok({})),
      PATCH: vi.fn(() => ok({})),
      DELETE: vi.fn(() => ok({})),
    },
    createApiClient: vi.fn(() => ({ GET, POST: vi.fn(), PATCH: vi.fn(), DELETE: vi.fn() })),
  };
});

const USER_BASE = {
  company_id: 'company-1',
  company_name: 'Northwind Traders Ltd',
  company_display_name: 'Northwind Traders Ltd',
  user_id: 'user-1',
  name: 'Asha Kapoor',
  role: 'corporate_finance_planners',
  role_id: 'corporate_finance_planners',
  role_name: 'Corporate Finance & Planners',
  permissions: ['read', 'upload', 'dashboard_view', 'kpi_view', 'chart_export'],
  actions: ['read', 'upload', 'dashboard_view', 'kpi_view', 'chart_export'],
  category_permissions: {},
};

const USER = USER_BASE as never;

const PERMISSIONS = ['read', 'upload', 'dashboard_view', 'kpi_view', 'chart_export'];

const COMPANY_ADMIN = {
  ...USER_BASE,
  role: 'company_admin',
  role_id: 'company_admin',
  role_name: 'Company Admin',
  permissions: ['read', 'manage_users', 'view_audit_log', 'view_cost', 'manage_settings'],
  actions: ['read', 'manage_users', 'view_audit_log', 'view_cost', 'manage_settings'],
} as never;

const COMPANY_ADMIN_PERMISSIONS = [
  'read',
  'manage_users',
  'view_audit_log',
  'view_cost',
  'manage_settings',
];

beforeEach(() => {
  pathname.current = '/ask';
  vi.unstubAllGlobals();
});

describe('sign-in screen accessibility (vitest-axe)', () => {
  it('the form passes axe with labelled fields and a named submit', async () => {
    vi.stubGlobal('fetch', vi.fn());
    const { container } = render(<SignInForm />);
    await expectNoSeriousViolations(container);

    expect(screen.getByLabelText('Work email')).toBeInTheDocument();
    expect(screen.getByLabelText('Password', { exact: true })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('the invalid-credentials error state passes axe', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Response.json({ error: 'invalid_credentials' }, { status: 401 })),
    );
    const user = userEvent.setup();
    const { container } = render(<SignInForm />);
    await user.type(screen.getByLabelText('Work email'), 'someone@example.com');
    await user.type(screen.getByLabelText('Password', { exact: true }), 'wrong');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(
      await screen.findByText(
        'That email or password doesn’t match. Check both and try again.',
      ),
    ).toBeInTheDocument();
    await expectNoSeriousViolations(container);
  });
});

describe('access-denied screen accessibility (vitest-axe)', () => {
  it('passes axe with the approved copy and capability-derived actions', async () => {
    requireCurrentUser.mockResolvedValue({
      company_id: 'company-1',
      company_name: 'Northwind Traders Ltd',
      company_display_name: 'Northwind Traders Ltd',
      role: 'corporate_finance_planners',
      role_id: 'corporate_finance_planners',
      role_name: 'Corporate Finance & Planners',
      permissions: ['read'],
      actions: ['read'],
    });
    const { container } = render(await PermissionDeniedPage());
    await expectNoSeriousViolations(container);

    expect(
      screen.getByRole('heading', { name: 'You don’t have access to this.' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Ask' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Go back' })).toBeInTheDocument();
  });
});

describe('upload screen accessibility (vitest-axe)', () => {
  it('the new-document form passes axe', async () => {
    const { container } = render(
      <UploadForm permissions={['upload']} categories={['board_report']} />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('radio', { name: 'New' })).toBeChecked();
  });

  it('the update-document form passes axe', async () => {
    const { container } = render(
      <UploadForm permissions={['upload']} categories={['board_report']} initialUploadType="update" />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('radio', { name: 'Update' })).toBeChecked();
  });
});

describe('documents screen accessibility (vitest-axe)', () => {
  it('empty, loading, error and populated states all pass axe', async () => {
    pathname.current = '/documents';

    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Response(JSON.stringify({ documents: [] }))),
    );
    const empty = render(<DocumentsLibrary user={USER} permissions={['read']} />);
    await waitFor(() => expect(screen.getByText('No documents yet')).toBeInTheDocument());
    await expectNoSeriousViolations(empty.container);
    empty.unmount();

    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})));
    const loading = render(<DocumentsLibrary user={USER} permissions={['read']} />);
    expect(screen.getByText('Loading documents')).toBeInTheDocument();
    await expectNoSeriousViolations(loading.container);
    loading.unmount();

    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Response(JSON.stringify({}), { status: 500 })),
    );
    const error = render(<DocumentsLibrary user={USER} permissions={['read']} />);
    await waitFor(() =>
      expect(
        screen.getByText('Documents are temporarily unavailable. Please try again.'),
      ).toBeInTheDocument(),
    );
    await expectNoSeriousViolations(error.container);
    error.unmount();

    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Response.json({
          documents: [
            {
              id: 'doc-1',
              filename: 'Q3 Management Report.pdf',
              category: 'board_report',
              period: '2026-Q3',
              status: 'committed',
              version: 2,
              pages: 18,
              updated_by: 'Asha Kapoor',
              updated_at: '2026-10-12T09:00:00Z',
            },
          ],
          total: 1,
          next_cursor: null,
        }),
      ),
    );
    const populated = render(<DocumentsLibrary user={USER} permissions={['read']} />);
    await waitFor(() =>
      expect(screen.getByText('Q3 Management Report.pdf')).toBeInTheDocument(),
    );
    await expectNoSeriousViolations(populated.container);
  });
});

describe('ask screen accessibility (vitest-axe)', () => {
  it('the empty state passes axe', async () => {
    const { container } = render(<AskScreen user={USER} permissions={PERMISSIONS} />);
    await expectNoSeriousViolations(container);

    expect(
      screen.getByRole('heading', { name: 'What would you like to know?' }),
    ).toBeInTheDocument();
    expect(
      screen.getByPlaceholderText('Ask about your documents'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send question' })).toBeInTheDocument();
  });

  it('the denied state passes axe and leaks nothing', async () => {
    const { container } = render(<AskScreen user={USER} permissions={[]} />);
    await expectNoSeriousViolations(container);
    expect(
      screen.queryByPlaceholderText('Ask about your documents'),
    ).toBeNull();
  });
});

describe('dashboard screen accessibility (vitest-axe)', () => {
  it('the sample-fallback state passes axe', async () => {
    pathname.current = '/dashboard';
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new Error('backend unavailable');
      }),
    );
    const { container } = render(
      <DashboardScreen user={USER} permissions={PERMISSIONS} />,
    );
    await waitFor(() =>
      expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument(),
    );
    await expectNoSeriousViolations(container);
  });
});

describe('charts screen accessibility (vitest-axe)', () => {
  it('the builder plus figure pass axe', async () => {
    pathname.current = '/charts';
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new Error('backend unavailable');
      }),
    );
    const { container } = render(
      <ChartsScreen user={USER} permissions={PERMISSIONS} />,
    );
    await waitFor(() =>
      expect(
        screen.getByRole('radiogroup', { name: 'Chart type' }),
      ).toBeInTheDocument(),
    );
    await expectNoSeriousViolations(container);
  });
});

describe('settings screen accessibility (vitest-axe)', () => {
  it('every pane passes axe once its section is selected', async () => {
    // Notifications reads `fetch` directly; the rest go through the mocked
    // API client. One valid payload per endpoint renders each pane's ready
    // state (not its error state) for axe to inspect.
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const path = String(input);
        if (path.endsWith('/notifications')) {
          return Response.json({
            contract_version: 1,
            items: [
              { event_type: 'ingestion_complete', email_enabled: true, push_enabled: false },
              { event_type: 'job_failed', email_enabled: false, push_enabled: false },
            ],
          });
        }
        return Response.json({}, { status: 200 });
      }),
    );
    pathname.current = '/settings';

    const panes = ['profile', 'notifications', 'users', 'audit', 'cost'] as const;
    for (const pane of panes) {
      window.location.hash = `#${pane}`;
      window.dispatchEvent(new HashChangeEvent('hashchange'));
      const view = render(<SettingsScreen user={COMPANY_ADMIN} permissions={COMPANY_ADMIN_PERMISSIONS} />);
      await waitFor(() => expect(screen.getByRole('navigation', { name: 'Settings sections' })).toBeInTheDocument());
      await expectNoSeriousViolations(view.container);
      view.unmount();
    }
  });
});

describe('users pane seat summary', () => {
  it('renders the server seat usage, not the length of the fetched list', async () => {
    // The contract test fixture returns no rows but a seat_usage of 3: the
    // header must follow the API's enforced count, otherwise a filtered or
    // partial list would silently change what "N of M users" means.
    pathname.current = '/settings';
    window.location.hash = '#users';
    window.dispatchEvent(new HashChangeEvent('hashchange'));

    render(<SettingsScreen user={COMPANY_ADMIN} permissions={COMPANY_ADMIN_PERMISSIONS} />);

    expect(await screen.findByText('3 of 5 users')).toBeInTheDocument();
  });
});
