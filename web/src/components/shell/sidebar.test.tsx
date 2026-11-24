import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { Sidebar } from '@/components/shell/sidebar';
import type { CurrentUser } from '@/lib/auth/current-user';

vi.mock('next/navigation', () => ({
  usePathname: () => '/ask',
}));

const USER = {
  company_id: 'company-1',
  company_name: 'Northwind Traders Ltd',
  company_display_name: 'Northwind Traders Ltd',
  user_id: 'user-1',
  role: 'corporate_finance_planners',
  role_id: 'corporate_finance_planners',
  role_name: 'Corporate Finance & Planners',
  name: 'Priya Nair',
  permissions: ['read'],
  actions: ['read'],
  category_permissions: {},
} as CurrentUser;

function renderSidebar() {
  return render(
    <Sidebar
      user={USER}
      permissions={['read']}
      collapsed={false}
      onOpenShortcuts={vi.fn()}
      onExpandSidebar={vi.fn()}
      onToggleCollapsed={vi.fn()}
    />,
  );
}

describe('Sidebar prototype chrome', () => {
  it('draws the prototype brand mark and name', () => {
    renderSidebar();
    expect(screen.getByText('F')).toHaveClass('size-6');
    expect(screen.getByText('FinSight AI')).toHaveClass('text-base');
    expect(screen.getAllByText('Northwind Traders Ltd').length).toBeGreaterThan(0);
  });

  it('draws the bordered prototype search box with the command key hint', () => {
    renderSidebar();
    const search = screen.getByRole('button', { name: 'Search pages and actions' });
    expect(search).toHaveClass('border-line');
    expect(search).toHaveClass('h-9');
    expect(search).toHaveClass('text-muted');
  });

  it('draws the prototype keyboard shortcuts row', () => {
    renderSidebar();
    const shortcuts = screen.getByRole('button', { name: 'Keyboard shortcuts' });
    expect(shortcuts).toHaveClass('text-xs');
    expect(shortcuts).toHaveClass('justify-between');
  });

  it('keeps the prototype footer rule above the account menu', () => {
    renderSidebar();
    const account = screen.getByLabelText('Account menu');
    expect(account.closest('div.border-t')).toHaveClass('pt-4');
  });

  it('draws the user name and user avatar initials in the account footer', () => {
    renderSidebar();
    // UserMenu shows user name (Priya Nair), not company name (Northwind Traders Ltd).
    expect(screen.getAllByText('Priya Nair').length).toBeGreaterThan(0);
    // Avatar shows user initials (PN), not company initial (N).
    expect(screen.getAllByText('PN').length).toBeGreaterThan(0);
    // Company name still appears at the top of the sidebar under the brand.
    expect(screen.getAllByText('Northwind Traders Ltd').length).toBeGreaterThan(0);
  });
});
