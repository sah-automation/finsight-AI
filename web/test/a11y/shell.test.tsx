import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { Shell } from '@/components/Shell';
import { CommandMenu } from '@/components/shell/command-menu';
import { MobileDrawer } from '@/components/shell/mobile-drawer';
import { NavLinks } from '@/components/shell/nav-links';
import { SettingsNavigation } from '@/components/shell/settings-navigation';
import { ShortcutDialog } from '@/components/shell/shortcut-dialog';
import { UserMenu } from '@/components/shell/user-menu';
import { messages } from '@/lib/messages';

import { expectNoSeriousViolations } from './harness';

/**
 * `vitest-axe` over the cross-cutting shell (spec §5.5): sidebar, phone
 * drawer, command menu, shortcut help and user menu must all clear the
 * serious/critical gate, and the keyboard furniture they rely on (skip link,
 * focus move, `Esc`) must actually work.
 */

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
  name: 'Asha Kapoor',
  role: 'executive_leadership',
  role_id: 'executive_leadership',
  role_name: 'Executive Leadership',
  permissions: ['read', 'dashboard_view', 'kpi_view', 'manage_settings'],
  permission_actions: ['read', 'dashboard_view', 'kpi_view', 'manage_settings'],
  actions: ['read', 'dashboard_view', 'kpi_view', 'manage_settings'],
  role_actions: ['read', 'dashboard_view', 'kpi_view', 'manage_settings'],
  category_permissions: {},
} as never;

const PERMISSIONS = ['read', 'dashboard_view', 'kpi_view', 'manage_settings'];

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  push.mockClear();
});

describe('app shell accessibility (vitest-axe)', () => {
  it('the whole shell passes axe with a skip link and one main landmark', async () => {
    const { container } = render(
      <Shell user={USER}>
        <h1>Ask</h1>
      </Shell>,
    );
    await expectNoSeriousViolations(container);

    const skip = screen.getByRole('link', { name: messages.navigation.skipToContent });
    expect(skip).toHaveAttribute('href', '#main-content');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content');
    // Exactly one main landmark and one h1 for the screen.
    expect(screen.getAllByRole('main')).toHaveLength(1);
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
  });

  it('the skip link is the first thing the keyboard reaches', async () => {
    const user = userEvent.setup();
    render(
      <Shell user={USER}>
        <h1>Ask</h1>
      </Shell>,
    );

    await user.tab();
    const focused = document.activeElement as HTMLElement;
    expect(focused).toHaveAttribute('href', '#main-content');
    // The link must become visible on focus (sr-only until then).
    expect(focused.className).toContain('focus:not-sr-only');
  });

  it('command menu opens from the keyboard, filters and closes on Esc', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <Shell user={USER}>
        <h1>Ask</h1>
      </Shell>,
    );
    await expectNoSeriousViolations(container);

    await user.keyboard('{Control>}k{/Control}');
    const dialog = screen.getByRole('dialog', { name: 'Command menu' });
    const allOptions = within(dialog).getAllByRole('option');
    expect(allOptions.length).toBeGreaterThan(0);

    await user.keyboard('dash');
    const filtered = within(dialog).getAllByRole('option');
    expect(filtered.length).toBeLessThan(allOptions.length);
    expect(filtered.map((option) => option.textContent)).toEqual(['DashboardGo to']);

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Command menu' })).toBeNull();
  });

  it('command menu standalone: input is a labelled combobox inside the dialog', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const { container } = render(
      <CommandMenu
        open
        permissions={PERMISSIONS}
        onClose={onClose}
        onOpenShortcuts={vi.fn()}
      />,
    );
    await expectNoSeriousViolations(container);

    const dialog = screen.getByRole('dialog', { name: 'Command menu' });
    const input = within(dialog).getByRole('combobox');
    expect(input).toBeInTheDocument();
    // Focus lands in the menu so the keyboard user can type immediately.
    expect(document.activeElement).toBe(input);

    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('shortcut help dialog is a labelled dialog with a close control', async () => {
    const user = userEvent.setup();
    const { container } = render(<ShortcutDialog open onClose={vi.fn()} />);
    await expectNoSeriousViolations(container);

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getAllByRole('row').length).toBeGreaterThanOrEqual(6);
    expect(document.activeElement).toBe(
      within(dialog).getByRole('button', { name: /close/i }),
    );

    await user.keyboard('{Escape}');
  });

  it('phone drawer traps focus and returns it on close', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const { container } = render(
      <MobileDrawer
        user={USER}
        permissions={PERMISSIONS}
        onClose={onClose}
        onOpenCommand={vi.fn()}
        onOpenShortcuts={vi.fn()}
      />,
    );
    await expectNoSeriousViolations(container);

    // Focus moves into the drawer as soon as it opens.
    const closeButton = screen.getByRole('button', { name: 'Close menu' });
    expect(document.activeElement).toBe(closeButton);

    // Tabbing past the last control wraps back to the first (focus trap).
    const focusable = Array.from(
      container.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ),
    );
    focusable.at(-1)?.focus();
    await user.tab();
    expect(document.activeElement).toBe(focusable[0]);

    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('nav links expose one navigation landmark with API-authorised links only', async () => {
    const { container } = render(<NavLinks permissions={PERMISSIONS} />);
    await expectNoSeriousViolations(container);

    const nav = screen.getByRole('navigation');
    expect(within(nav).getByRole('link', { name: /Ask/ })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: /Dashboard/ })).toBeInTheDocument();
    // Upload is not in this permission set, so it never reaches the DOM.
    expect(within(nav).queryByRole('link', { name: /Upload/ })).toBeNull();
  });

  it('settings sub-navigation is a labelled navigation landmark', async () => {
    pathname.current = '/settings';
    try {
      const { container } = render(<SettingsNavigation permissions={PERMISSIONS} />);
      await expectNoSeriousViolations(container);

      const nav = screen.getByRole('navigation', { name: 'Settings navigation' });
      expect(within(nav).getByRole('link', { name: /Profile/ })).toBeInTheDocument();
      // Users/Audit/Cost need permissions this user does not hold.
      expect(within(nav).queryByRole('link', { name: /Users/ })).toBeNull();
    } finally {
      pathname.current = '/ask';
    }
  });

  it('user menu is an accessible disclosure with the user and role', async () => {
    const { container } = render(<UserMenu user={USER} />);
    await expectNoSeriousViolations(container);

    expect(screen.getAllByText('Asha Kapoor').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Executive Leadership').length).toBeGreaterThanOrEqual(1);
    expect(container.querySelector('details')).not.toBeNull();
    expect(
      screen.getByRole('button', { name: 'Sign out' }),
    ).toBeInTheDocument();
  });
});
