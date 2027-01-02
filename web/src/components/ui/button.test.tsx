import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Button } from '@/components/ui/button';

describe('Button', () => {
  it('uses the default text-button sizing contract', () => {
    render(<Button>Save</Button>);

    const button = screen.getByRole('button', { name: 'Save' });
    expect(button.className).toMatch(/\bmin-h-11\b/);
    expect(button.className).toMatch(/\bpx-4\b/);
    expect(button.className).toMatch(/\btext-sm\b/);
  });

  it('uses the icon sizing contract without default text padding/height', () => {
    render(
      <Button size="icon" aria-label="Close">
        X
      </Button>,
    );

    const button = screen.getByRole('button', { name: 'Close' });
    expect(button.className).toMatch(/\bmin-h-11\b/);
    expect(button.className).toMatch(/\bmin-w-11\b/);
    expect(button.className).toMatch(/\bp-0\b/);
    expect(button.className).toMatch(/\bshell:min-h-9\b/);
    expect(button.className).toMatch(/\bshell:min-w-9\b/);
    expect(button.className).not.toMatch(/\bpx-4\b/);
    expect(button.className).not.toMatch(/\btext-sm\b/);
  });
});
