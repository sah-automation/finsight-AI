import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { afterEach } from 'vitest';

import { SignInForm } from '@/app/sign-in/sign-in-form';
import { signInMessage } from '@/lib/messages';

const router = { replace: vi.fn(), refresh: vi.fn(), push: vi.fn() };

vi.mock('next/navigation', () => ({
  useRouter: () => router,
}));

function fill(email: string, password: string) {
  fireEvent.change(screen.getByLabelText('Work email'), { target: { value: email } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } });
}

describe('SignInForm', () => {
  const originalFetch = global.fetch;

  afterEach(() => {
    global.fetch = originalFetch;
    router.replace.mockClear();
    router.refresh.mockClear();
  });

  it('shows the invalid request message with no fetch when input is empty', async () => {
    global.fetch = vi.fn();
    render(<SignInForm />);
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(
      await screen.findByText(signInMessage('invalid_request') as string),
    ).toBeInTheDocument();
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it('shows wrong password message for invalid credentials', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ error: 'invalid_credentials' }, { status: 401 }),
    ) as typeof fetch;

    render(<SignInForm />);
    fill('user@example.com', 'wrong');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(
      await screen.findByText(
        'That email or password doesn’t match. Check both and try again.',
      ),
    ).toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it('disables the form and replaces sign-in with retry during an outage', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ error: 'temporarily_unavailable' }, { status: 503 }),
    ) as typeof fetch;

    render(<SignInForm />);
    fill('user@example.com', 'secret');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(
      await screen.findByText(
        'Sign in is temporarily unavailable. Please try again in a few minutes.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Work email')).toBeDisabled();
    expect(screen.getByLabelText('Password')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByLabelText('Work email')).toBeEnabled();
    expect(screen.getByLabelText('Password')).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('shows locked account message', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ error: 'account_locked' }, { status: 423 }),
    ) as typeof fetch;

    render(<SignInForm />);
    fill('locked@example.com', 'something');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByText(signInMessage('account_locked') as string)).toBeInTheDocument();
  });

  it('redirects to the BFF-supplied path after sign in', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ redirectTo: '/settings' }, { status: 200 }),
    ) as typeof fetch;

    render(<SignInForm />);
    fill('admin@example.com', 'secret');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    await waitFor(() => {
      expect(router.replace).toHaveBeenCalledWith('/settings');
      expect(router.refresh).toHaveBeenCalled();
    });
    const body = JSON.parse(String((global.fetch as ReturnType<typeof vi.fn>).mock.calls[0]?.[1]?.body as string));

    expect(body).toEqual({ email: 'admin@example.com', password: 'secret' }); // pragma: allowlist secret
  });

  it('does not store tokens in browser storage', () => {
    render(<SignInForm />);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it('shows set-new-password form when sign-in requires a password reset', async () => {
    global.fetch = vi.fn(async () =>
      Response.json({ passwordResetRequired: true, username: 'newadmin@testcompany.com' }, { status: 200 }),
    ) as typeof fetch;

    render(<SignInForm />);
    fill('newadmin@testcompany.com', 'TempPassword123!');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByText('Set a new password')).toBeInTheDocument();
    expect(screen.getByLabelText('New password')).toBeInTheDocument();
    expect(screen.getByLabelText('Confirm new password')).toBeInTheDocument();
  });

  it('submits new password and redirects on success', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({ passwordResetRequired: true, username: 'newadmin@testcompany.com' }, { status: 200 }))
      .mockResolvedValueOnce(Response.json({ redirectTo: '/settings' }, { status: 200 }));
    global.fetch = fetchMock as typeof fetch;

    render(<SignInForm />);
    fill('newadmin@testcompany.com', 'TempPassword123!');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));

    await screen.findByText('Set a new password');
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'NewPass123!' } }); // pragma: allowlist secret
    fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'NewPass123!' } }); // pragma: allowlist secret
    fireEvent.click(screen.getByRole('button', { name: 'Set password and sign in' }));

    await waitFor(() => {
      expect(router.replace).toHaveBeenCalledWith('/settings');
    });
    const body = JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body));
    expect(body).toEqual({ username: 'newadmin@testcompany.com', newPassword: 'NewPass123!' }); // pragma: allowlist secret
  });

  it('shows mismatch error without calling API', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({ passwordResetRequired: true, username: 'newadmin@testcompany.com' }, { status: 200 }));
    global.fetch = fetchMock as typeof fetch;

    render(<SignInForm />);
    fill('newadmin@testcompany.com', 'TempPassword123!');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await screen.findByText('Set a new password');

    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'NewPass123!' } });
    fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'Different123!' } });
    fireEvent.click(screen.getByRole('button', { name: 'Set password and sign in' }));

    expect(await screen.findByText('Passwords do not match.')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
