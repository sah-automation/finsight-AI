import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { SegmentedControl } from './segmented-control';

describe('SegmentedControl (#387)', () => {
  it('renders a labelled radiogroup with the visible label only', () => {
    render(
      <SegmentedControl
        label="Upload type"
        labelId="ut-label"
        name="ut"
        options={[
          { value: 'new', label: 'New' },
          { value: 'update', label: 'Update' },
        ]}
        value="new"
        onChange={() => {}}
        maxW="max-w-[280px]"
      />,
    );

    const group = screen.getByRole('radiogroup', { name: 'Upload type' });
    expect(group.getAttribute('aria-label')).toBeNull();
    expect(group.getAttribute('aria-labelledby')).toBe('ut-label');
    expect(document.getElementById('ut-label')).toHaveTextContent('Upload type');
    expect(document.getElementById('ut-label')).not.toHaveClass('sr-only');
  });

  it('applies the selected styling to the active option', () => {
    render(
      <SegmentedControl
        label="Status"
        labelId="st-label"
        name="st"
        options={[
          { value: 'draft', label: 'Draft' },
          { value: 'final', label: 'Final' },
        ]}
        value="final"
        onChange={() => {}}
      />,
    );

    const finalInput = screen.getByRole('radio', { name: 'Final' });
    expect(finalInput).toBeChecked();
    expect(finalInput.closest('label')).toHaveClass('bg-surface');
    expect(finalInput.closest('label')).toHaveClass('text-primary');
    const draftInput = screen.getByRole('radio', { name: 'Draft' });
    expect(draftInput.closest('label')).not.toHaveClass('bg-surface');
  });

  it('calls onChange with the clicked option value', () => {
    const onChange = vi.fn();
    render(
      <SegmentedControl
        label="Status"
        labelId="st-label"
        name="st"
        options={[
          { value: 'draft', label: 'Draft' },
          { value: 'final', label: 'Final' },
        ]}
        value="draft"
        onChange={onChange}
      />,
    );

    fireEvent.click(screen.getByRole('radio', { name: 'Final' }));
    expect(onChange).toHaveBeenCalledWith('final');
  });

  it('renders the error message below when provided', () => {
    render(
      <SegmentedControl
        label="Status"
        labelId="st-label"
        name="st"
        options={[
          { value: 'draft', label: 'Draft' },
          { value: 'final', label: 'Final' },
        ]}
        value="draft"
        onChange={() => {}}
        error="Required"
      />,
    );

    expect(screen.getByText('Required')).toHaveClass('text-xs');
    expect(screen.getByText('Required')).toHaveClass('text-negative');
  });
});
