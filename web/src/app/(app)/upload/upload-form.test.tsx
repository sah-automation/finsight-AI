import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { UploadForm } from '@/app/(app)/upload/upload-form';
import { messages } from '@/lib/messages';

function renderForm() {
  return render(
    <UploadForm permissions={['upload']} categories={['board_report']} />,
  );
}

describe('UploadForm fields', () => {
  it('sizes the category select like the prototype .input (44px touch, 40px desktop)', () => {
    renderForm();

    const select = screen.getByLabelText(messages.upload.category);
    // Fixed height (prototype .input { height:40px }) — min-height on native
    // selects is engine-dependent and can collapse below the intended size.
    expect(select).toHaveClass('h-11');
    expect(select).toHaveClass('shell:h-10');
    expect(select).toHaveClass('text-base');
    expect(select).toHaveClass('shell:text-sm');
    expect(select.id).toBe('category');
    // The visible label is the only label: no duplicate aria-label.
    expect(select.getAttribute('aria-label')).toBeNull();
  });

  it('sizes the period input like the prototype .input', () => {
    renderForm();

    const period = screen.getByLabelText(messages.upload.period);
    expect(period).toHaveClass('h-11');
    expect(period).toHaveClass('shell:h-10');
    expect(period).toHaveClass('text-base');
    expect(period).toHaveClass('shell:text-sm');
    expect(period.id).toBe('period');
    expect(period.getAttribute('aria-label')).toBeNull();
  });

  it('sizes the replaces input like the prototype .input in update mode', () => {
    renderForm();

    fireEvent.click(screen.getByRole('radio', { name: messages.upload.update }));

    const replaces = screen.getByLabelText(messages.upload.replaces);
    expect(replaces).toHaveClass('h-11');
    expect(replaces).toHaveClass('shell:h-10');
    expect(replaces.id).toBe('replaces');
  });

  it('labels each radiogroup with its visible label only', () => {
    renderForm();

    const typeGroup = screen.getByRole('radiogroup', { name: messages.upload.uploadType });
    expect(typeGroup.getAttribute('aria-label')).toBeNull();
    expect(typeGroup.getAttribute('aria-labelledby')).toBe('upload-type-label');
    expect(document.getElementById('upload-type-label')).toHaveTextContent(
      messages.upload.uploadType,
    );
    expect(document.getElementById('upload-type-label')).not.toHaveClass('sr-only');

    const statusGroup = screen.getByRole('radiogroup', { name: messages.upload.status });
    expect(statusGroup.getAttribute('aria-label')).toBeNull();
    expect(statusGroup.getAttribute('aria-labelledby')).toBe('status-label');
    expect(document.getElementById('status-label')).not.toHaveClass('sr-only');
  });

  it('matches the Ask page heading size in the header bar', () => {
    renderForm();

    const heading = screen.getByRole('heading', { level: 1, name: messages.upload.title });
    expect(heading).toHaveClass('text-[18px]');
    expect(heading).toHaveClass('leading-[26px]');
  });

  it('keeps the drop zone prompt at the prototype 14px', () => {
    renderForm();

    const prompt = screen.getByText(messages.upload.dragFilesHere);
    expect(prompt.closest('div')).toHaveClass('text-sm');
  });

  it('uses the prototype 36px buttons on desktop', () => {
    renderForm();

    const cancel = screen.getByRole('link', { name: messages.upload.cancel });
    expect(cancel).toHaveClass('shell:min-h-9');
    const submit = screen.getByRole('button', { name: messages.upload.submit });
    expect(submit).toHaveClass('shell:min-h-9');
  });
});
