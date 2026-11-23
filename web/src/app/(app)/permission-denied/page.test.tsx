import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import PermissionDeniedPage from '@/app/(app)/permission-denied/page';
import type { CurrentUser } from '@/lib/auth/current-user';

const requireCurrentUser = vi.fn(async () => user);

const user = {
  company_id: 'company-1',
  company_name: 'Northwind Traders Ltd',
  company_display_name: 'Northwind Traders Ltd',
  role: 'corporate_finance_planners',
  role_id: 'corporate_finance_planners',
  role_name: 'Corporate Finance & Planners',
  permissions: ['read'],
  actions: ['read'],
} as CurrentUser;

vi.mock('@/lib/auth/server-session', () => ({
  requireCurrentUser: () => requireCurrentUser(),
}));

describe('PermissionDeniedPage', () => {
  it('shows the approved denial copy and capability-derived home action', async () => {
    render(await PermissionDeniedPage());

    expect(
      screen.getByRole('heading', { name: 'You don’t have access to this.' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        'Your role, Corporate Finance & Planners, can’t open this page. If you think this is a mistake, ask your administrator.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Ask' })).toHaveAttribute(
      'href',
      '/ask',
    );
    expect(screen.getByRole('button', { name: 'Go back' })).toBeInTheDocument();
  });

  it('returns to the previous page when Go back is selected', async () => {
    const userEventSetup = userEvent.setup();
    const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
    render(await PermissionDeniedPage());

    await userEventSetup.click(screen.getByRole('button', { name: 'Go back' }));

    expect(back).toHaveBeenCalledOnce();
  });
});
