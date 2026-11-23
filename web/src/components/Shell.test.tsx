import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { Shell } from '@/components/Shell';

vi.mock('next/navigation', () => ({
  usePathname: () => '/ask',
  useRouter: () => ({ push: vi.fn() }),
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

describe('Shell command menu', () => {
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
  });
});
