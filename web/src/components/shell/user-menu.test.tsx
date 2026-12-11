import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { UserMenu } from '@/components/shell/user-menu';

const USER = {
  company_id: 'company-1',
  company_name: 'Acme',
  company_display_name: 'Acme',
  user_id: 'user-1',
  role: 'company_admin',
  role_id: 'company_admin',
  role_name: null,
  permissions: ['manage_settings'],
  permission_actions: ['manage_settings'],
  actions: ['manage_settings'],
  role_actions: ['manage_settings'],
  category_permissions: {},
};

describe('UserMenu', () => {
  it('shows company name and role and offers sign out', () => {
    render(<UserMenu user={USER as never} />);

    expect(screen.getAllByText('Acme').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Company Admin').length).toBeGreaterThan(0);
    const form = screen.getByRole('button', { name: 'Sign out' }).closest('form');
    expect(form).toHaveAttribute('action', '/api/auth/sign-out');
    expect(form).toHaveAttribute('method', 'post');
  });

  it('paints the prototype light-grey avatar in the footer', () => {
    render(<UserMenu user={USER as never} />);

    const avatar = screen.getByText('A');
    expect(avatar).toHaveClass('bg-subtle');
    expect(avatar).toHaveClass('text-primary');
    expect(avatar).not.toHaveClass('bg-inverse');
  });

  it('shows the uploaded profile photo instead of initials', () => {
    const { container } = render(
      <UserMenu
        user={
          {
            ...USER,
            photo: 'https://finsight-prod-documents.s3.us-east-1.amazonaws.com/avatar.png',
          } as never
        }
      />,
    );

    const photo = container.querySelector('img');
    expect(photo).not.toBeNull();
    expect(photo).toHaveAttribute(
      'src',
      'https://finsight-prod-documents.s3.us-east-1.amazonaws.com/avatar.png',
    );
    // The accessible name is the visible name beside it, so the image itself
    // stays decorative.
    expect(photo).toHaveAttribute('alt', '');
    expect(screen.queryByText('A')).toBeNull();
  });

  it('anchors the popup flush to the sidebar edges', () => {
    render(<UserMenu user={USER as never} />);

    const popup = screen.getByRole('button', { name: 'Sign out' }).closest('div.absolute');
    expect(popup).not.toBeNull();
    // -16px offset + width + 32px spans the sidebar's own padding box, so the
    // popup lines up with the sidebar edges instead of floating inside them.
    expect(popup).toHaveClass('-left-4');
    expect(popup).toHaveClass('w-[calc(100%+2rem)]');
    expect(popup).not.toHaveClass('left-0');
  });

  it('offers a close button that dismisses the popup', () => {
    render(<UserMenu user={USER as never} />);

    const details = screen.getByRole('button', { name: 'Sign out' }).closest('details') as HTMLDetailsElement;
    expect(details).not.toBeNull();
    details.open = true;

    fireEvent.click(screen.getByRole('button', { name: 'Close' }));

    expect(details.open).toBe(false);
    const summary = details.querySelector('summary')!;
    expect(summary).toHaveFocus();
  });
});
