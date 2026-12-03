import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import SignInPage from '@/app/sign-in/page';

const router = { replace: vi.fn(), refresh: vi.fn(), push: vi.fn() };

vi.mock('next/navigation', () => ({
  redirect: vi.fn(),
  useRouter: () => router,
}));

vi.mock('@/lib/auth/server-session', () => ({
  getServerSession: vi.fn(async () => ({ status: 'anonymous' })),
}));

vi.mock('@/app/sign-in/session-expiry-cleanup', () => ({
  SessionExpiryCleanup: () => null,
}));

describe('SignInPage', () => {
  it('matches the prototype sign-in structure and copy', async () => {
    render(
      await SignInPage({
        searchParams: Promise.resolve({}),
      }),
    );

    expect(
      screen.getByText(
        'Ask questions about your financial documents. Every number links to its source.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Work email')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Forgot password?' })).toBeInTheDocument();
    expect(
      screen.getByText(/Your data stays in your company workspace\./),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Need access\? Contact your administrator\./),
    ).toBeInTheDocument();
  });

  it('shows the session-ended notice in the sign-in message area', async () => {
    render(
      await SignInPage({
        searchParams: Promise.resolve({ reason: 'expired' }),
      }),
    );

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Your session ended. Please sign in again.',
    );
  });
});
