import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InlineNotice } from '@/components/ui/inline-notice';
import { Input } from '@/components/ui/input';
import { PageHeader } from '@/components/ui/page-header';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { Select } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';

import { expectNoSeriousViolations } from './harness';

/**
 * `vitest-axe` over the shared UI primitives: every primitive in the states it
 * is drawn in must produce zero serious/critical violations (spec §5.5).
 */

describe('UI primitives accessibility (vitest-axe)', () => {
  it('Button variants', async () => {
    const { container } = render(
      <div>
        <Button type="button">Save</Button>
        <Button type="button" variant="secondary">
          Cancel
        </Button>
        <Button type="button" variant="ghost">
          Dismiss
        </Button>
        <Button type="button" disabled>
          Saving…
        </Button>
      </div>,
    );
    await expectNoSeriousViolations(container);
  });

  it('EmptyState with and without an action', async () => {
    const { container: withAction } = render(
      <EmptyState
        title="No documents yet"
        description="Upload a document to get started."
        action={<Button type="button">Upload a document</Button>}
      />,
    );
    await expectNoSeriousViolations(withAction);

    const { container: withoutAction } = render(<EmptyState title="Nothing here" />);
    await expectNoSeriousViolations(withoutAction);
  });

  it('InlineNotice tones carry text and a live role, not colour alone', async () => {
    const { container } = render(
      <div>
        <InlineNotice tone="info">Your export is being prepared.</InlineNotice>
        <InlineNotice tone="warning">Figures marked Updating may change.</InlineNotice>
        <InlineNotice tone="error">Upload failed. Try again.</InlineNotice>
        <InlineNotice tone="error" role="status">
          Saved just now.
        </InlineNotice>
      </div>,
    );
    await expectNoSeriousViolations(container);

    // The status and alert roles are what a screen reader announces.
    expect(screen.getAllByRole('status').length).toBeGreaterThanOrEqual(3);
    expect(screen.getByRole('alert')).toHaveTextContent('Upload failed. Try again.');
  });

  it('Input, Select and labelled form controls', async () => {
    const { container } = render(
      <form>
        <label htmlFor="a11y-email">Work email</label>
        <Input id="a11y-email" name="email" type="email" autoComplete="username" />

        <label htmlFor="a11y-category">Category</label>
        <Select id="a11y-category" name="category" defaultValue="finance">
          <option value="finance">Finance</option>
          <option value="legal">Legal</option>
        </Select>

        <label htmlFor="a11y-ro">Read-only note</label>
        <Input id="a11y-ro" name="note" readOnly value="Locked" onChange={() => {}} />
      </form>,
    );
    await expectNoSeriousViolations(container);
  });

  it('PageHeader renders one h1 with its description', async () => {
    const { container } = render(
      <PageHeader
        title="Documents"
        description="Everything your company has uploaded."
        actions={<Button type="button">Upload</Button>}
      />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('heading', { level: 1, name: 'Documents' })).toBeInTheDocument();
  });

  it('SegmentedControl exposes a labelled radiogroup with its error', async () => {
    const onChange = vi.fn();
    const { container } = render(
      <SegmentedControl
        label="View"
        name="a11y-view"
        value="library"
        onChange={onChange}
        error="Choose at least one period."
        options={[
          { value: 'library', label: 'Library' },
          { value: 'recycle', label: 'Recycle bin' },
        ]}
      />,
    );
    await expectNoSeriousViolations(container);

    const group = screen.getByRole('radiogroup', { name: 'View' });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Library' })).toBeChecked();
    expect(screen.getByText('Choose at least one period.')).toBeInTheDocument();
  });

  it('Switch exposes role=switch in both states', async () => {
    const { container, rerender } = render(
      <Switch aria-label="Weekly digest" checked={false} onCheckedChange={() => {}} />,
    );
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('switch', { name: 'Weekly digest' })).toHaveAttribute(
      'aria-checked',
      'false',
    );

    rerender(<Switch aria-label="Weekly digest" checked onCheckedChange={() => {}} />);
    await expectNoSeriousViolations(container);
    expect(screen.getByRole('switch', { name: 'Weekly digest' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
  });
});
