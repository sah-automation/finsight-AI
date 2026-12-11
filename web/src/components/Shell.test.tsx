import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { Shell } from '@/components/Shell';

const { push, pathname } = vi.hoisted(() => ({
  push: vi.fn(),
  pathname: { current: '/ask' },
}));

vi.mock('next/navigation', () => ({
  usePathname: () => pathname.current,
  useRouter: () => ({ push }),
}));

const USER = {
  company_id: 'company-1',
  company_name: 'Northwind Traders Ltd',
  company_display_name: 'Northwind Traders Ltd',
  user_id: 'user-1',
  role: 'executive_leadership',
  role_id: 'executive_leadership',
  role_name: 'Executive Leadership',
  permissions: ['read', 'dashboard_view', 'kpi_view'],
  permission_actions: ['read', 'dashboard_view', 'kpi_view'],
  actions: ['read', 'dashboard_view', 'kpi_view'],
  role_actions: ['read', 'dashboard_view', 'kpi_view'],
  category_permissions: {},
};

const SETTINGS_USER = {
  ...USER,
  permissions: ['manage_settings', 'manage_users', 'view_audit_log', 'view_documents'],
  permission_actions: ['manage_settings', 'manage_users', 'view_audit_log', 'view_documents'],
  actions: ['manage_settings', 'manage_users', 'view_audit_log', 'view_documents'],
  role_actions: ['manage_settings', 'manage_users', 'view_audit_log', 'view_documents'],
};

describe('Shell command menu', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    push.mockClear();
    pathname.current = '/ask';
    window.location.hash = '';
  });

  it('opens with the keyboard and lists only API-authorized commands', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.keyboard('{Control>}k{/Control}');

    const dialog = screen.getByRole('dialog', { name: 'Command menu' });
    const options = within(dialog).getAllByRole('option');
    expect(options.map((option) => option.textContent)).toEqual([
      'DashboardGo to',
      'AskGo to',
      'ChartsGo to',
      'DocumentsGo to',
      'ProfileSettings',
      'NotificationsSettings',
      'Keyboard shortcutsHelp',
      'Sign outAccount',
    ]);
    expect(within(dialog).queryByRole('option', { name: /Upload document/ })).toBeNull();
    expect(within(dialog).queryByRole('option', { name: /Users/ })).toBeNull();
    // Prototype `.cl li[aria-selected=true]` highlights with the grey token.
    expect(options[0]).toHaveClass('bg-subtle');
    expect(options[0]).not.toHaveClass('bg-accent-subtle');
  });

  it('opens from Search and shows the keyboard shortcut help', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.click(
      screen.getAllByRole('button', { name: 'Search pages and actions' })[0]!,
    );
    expect(screen.getByRole('dialog', { name: 'Command menu' })).toBeInTheDocument();

    await user.keyboard('{Escape}');
    await user.keyboard('?');
    const shortcuts = screen.getByRole('dialog', { name: 'Keyboard shortcuts' });
    expect(within(shortcuts).getByText('Focus the question box (Ask page)')).toBeInTheDocument();
    expect(within(shortcuts).getByText('Open the command menu')).toBeInTheDocument();
    // Prototype `.hp` renders each key in its own kbd chip.
    expect(shortcuts.querySelector('td kbd')?.textContent).toBe('/');
  });

  it('opens the phone drawer, moves focus into it, and restores focus on Escape', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    const menuButton = screen.getByRole('button', { name: 'Open menu' });
    await user.click(menuButton);

    const drawer = screen.getByRole('dialog', { name: 'Navigation menu' });
    expect(within(drawer).getByRole('link', { name: 'Ask' })).toBeInTheDocument();
    expect(within(drawer).getByRole('button', { name: 'Close menu' })).toHaveFocus();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Navigation menu' })).toBeNull();
    expect(menuButton).toHaveFocus();
  });

  it('remembers the desktop sidebar collapse preference', async () => {
    const user = userEvent.setup();
    const first = render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }));
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument();
    expect(localStorage.getItem('fs_side')).toBe('1');

    first.unmount();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );
    expect(await screen.findByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument();
  });

  it('shows only API-authorized Settings sections', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.click(screen.getByRole('button', { name: 'Settings' }));
    expect(screen.getByRole('link', { name: 'Profile' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Notifications' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Users' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'Audit log' })).toBeNull();
  });

  it('focuses the question box with / and ignores shortcuts while typing', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <textarea aria-label="Question" data-shell-question />
      </Shell>,
    );

    const question = screen.getByRole('textbox', { name: 'Question' });
    await user.keyboard('/');
    expect(question).toHaveFocus();

    await user.keyboard('?');
    expect(screen.queryByRole('dialog', { name: 'Keyboard shortcuts' })).toBeNull();
  });

  it('opens the shortcut help from the sidebar control', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.click(screen.getByRole('button', { name: 'Keyboard shortcuts' }));
    expect(screen.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeInTheDocument();
  });

  it('uses the current-user actions alias for every authorized surface', async () => {
    const user = userEvent.setup();
    render(
      <Shell
        user={
          {
            ...USER,
            permissions: [],
            permission_actions: [],
            actions: ['read'],
          } as never
        }
      >
        <h1>Ask</h1>
      </Shell>,
    );

    expect(screen.getByRole('link', { name: 'Ask' })).toBeInTheDocument();

    await user.keyboard('{Control>}k{/Control}');
    expect(
      screen.getByRole('option', { name: /Ask/ }),
    ).toBeInTheDocument();
  });

  it('filters commands and opens the selected route', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.keyboard('{Control>}k{/Control}');
    const input = screen.getByRole('combobox');
    await user.type(input, 'Charts');

    expect(screen.getAllByRole('option')).toHaveLength(1);
    await user.keyboard('{Enter}');
    expect(push).toHaveBeenCalledWith('/charts');
  });

  it('switches settings panes in one click from the command menu on /settings', async () => {
    pathname.current = '/settings';
    const user = userEvent.setup();
    render(
      <Shell user={SETTINGS_USER as never}>
        <h1>Settings</h1>
      </Shell>,
    );

    await user.keyboard('{Control>}k{/Control}');
    const input = screen.getByRole('combobox');
    await user.type(input, 'Audit');
    await user.keyboard('{Enter}');

    // A same-path router.push('/settings#audit') is a pushState, which never
    // fires hashchange, so the pane only changed on the next click. The menu
    // must set the hash directly instead.
    expect(push).not.toHaveBeenCalled();
    expect(window.location.hash).toBe('#audit');
  });

  it('stops at the last command instead of wrapping to the first', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.keyboard('{Control>}k{/Control}');
    const options = screen.getAllByRole('option');
    for (let index = 0; index < options.length; index += 1) {
      await user.keyboard('{ArrowDown}');
    }

    expect(options.at(-1)).toHaveAttribute('aria-selected', 'true');
  });

  it('shows the command-key hint and the mobile product mark', () => {
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    const search = screen.getAllByRole('button', {
      name: 'Search Ctrl K',
    })[0]!;
    expect(within(search).getByText(/Ctrl K|⌘ K/)).toBeInTheDocument();
    expect(
      within(screen.getByRole('link', { name: 'FinSight AI' })).getByText('F'),
    ).toBeInTheDocument();
  });

  it('hides user text when the desktop sidebar is collapsed', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER as never}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }));

    const details = screen.getByTestId('user-menu');
    const summary = details.querySelector('summary')!;
    expect(within(summary).queryByText('Northwind Traders Ltd')).toBeNull();
    expect(within(summary).queryByText('Executive Leadership')).toBeNull();
  });
});
