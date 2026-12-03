import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { NavLinks } from '@/components/shell/nav-links';

vi.mock('next/navigation', () => ({
  usePathname: () => '/ask',
}));

describe('NavLinks', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders only navigation the user may access', () => {
    render(<NavLinks permissions={['approve', 'read', 'view_original']} />);

    expect(screen.getByRole('link', { name: 'Ask' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Documents' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Upload' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
  });

  it('marks the current route as the current page', () => {
    render(<NavLinks permissions={['read']} />);
    expect(screen.getByRole('link', { name: 'Ask' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });

  it('paints navigation with the prototype stroke icons', () => {
    render(<NavLinks permissions={['read']} />);
    const ask = screen.getByRole('link', { name: 'Ask' });
    expect(ask.querySelector('svg')?.getAttribute('viewBox')).toBe('0 0 24 24');
    expect(ask.querySelector('path')?.getAttribute('d')).toBe(
      'M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-5.4A8 8 0 1 1 21 12z',
    );
  });

  it('marks the current route grey like the prototype, not accent', () => {
    render(<NavLinks permissions={['read']} />);
    const ask = screen.getByRole('link', { name: 'Ask' });
    expect(ask).toHaveClass('bg-subtle');
    expect(ask).toHaveClass('text-primary');
    expect(ask).not.toHaveClass('bg-accent-subtle');
  });

  it('shows a permission message when nothing is accessible', () => {
    render(<NavLinks permissions={[]} />);
    expect(screen.getByText("You don’t have access to this.")).toBeInTheDocument();
  });
});
