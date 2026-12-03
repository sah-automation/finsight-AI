import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import UploadPage from '@/app/(app)/upload/page';

vi.mock('@/lib/auth/server-session', () => ({
  requireCurrentUser: vi.fn(async () => ({
    company_id: 'company-1',
    company_name: 'Acme',
    company_display_name: 'Acme',
    user_id: 'user-1',
    role: 'corporate_finance_planners',
    role_id: 'corporate_finance_planners',
    role_name: 'Corporate Finance Planner',
    permissions: ['read', 'upload'],
    permission_actions: ['read', 'upload'],
    actions: ['read', 'upload'],
    role_actions: [],
    category_permissions: { budget: ['read', 'upload'] },
  })),
  requirePageAccess: vi.fn(),
}));

describe('UploadPage', () => {
  // §7.4: the Documents drawer's "Update document" links to
  // /upload?type=update, and the page must open the form on Update.
  it('opens the form on Update when the type parameter says so', async () => {
    render(await UploadPage({ searchParams: Promise.resolve({ type: 'update' }) }));

    expect(screen.getByRole('radio', { name: 'Update' })).toBeChecked();
  });

  it('keeps New as the default without the type parameter', async () => {
    render(await UploadPage({ searchParams: Promise.resolve({}) }));

    expect(screen.getByRole('radio', { name: 'New' })).toBeChecked();
  });
});
