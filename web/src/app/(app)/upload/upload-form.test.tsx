import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { UploadForm } from '@/app/(app)/upload/upload-form';
import { messages } from '@/lib/messages';
import { ACCEPTED_EXTENSIONS } from '@/lib/upload/limits';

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

  // §7.4: the Documents drawer's "Update document" hands over `?type=update`,
  // and the page passes it through as the initial upload type.
  it('starts on Update when initialUploadType says so', () => {
    render(
      <UploadForm
        permissions={['upload']}
        categories={['board_report']}
        initialUploadType="update"
      />,
    );

    expect(screen.getByRole('radio', { name: messages.upload.update })).toBeChecked();
    // Update mode shows the document-to-replace field.
    expect(screen.getByLabelText(messages.upload.replaces)).toBeInTheDocument();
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

type FetchLike = (input: string, init?: RequestInit) => Response;

function jsonResponse(payload: unknown, status = 200): Response {
  const response = {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
    text: async () => JSON.stringify(payload),
    clone: () => response,
  };
  return response as unknown as Response;
}

function mockFetch(handler: FetchLike) {
  const spy = vi.fn(async (input: unknown, init?: RequestInit) =>
    handler(String(input), init),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

function fillValidForm() {
  fireEvent.change(screen.getByLabelText(messages.upload.category), {
    target: { value: 'board_report' },
  });
  fireEvent.change(screen.getByLabelText(messages.upload.period), {
    target: { value: '2026-Q3' },
  });
}

function dropFiles(names: string[]) {
  const zone = screen
    .getAllByRole('button')
    .find((b) => (b.textContent ?? '').includes(messages.upload.dragFilesHere))!;
  const files = names.map((name) => new File(['data'], name));
  fireEvent.drop(zone, { dataTransfer: { files } });
}

describe('UploadForm limits and copy (#387)', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('advertises the single-source file types on the file input', () => {
    renderForm();

    const input = screen.getByLabelText(messages.upload.file);
    expect(input).toHaveAttribute(
      'accept',
      ACCEPTED_EXTENSIONS.map((ext) => `.${ext}`).join(','),
    );
  });

  it('shows a display name for each category while submitting the raw value', () => {
    renderForm();

    expect(screen.getByRole('option', { name: 'Board report' })).toHaveValue(
      'board_report',
    );
  });

  it('rejects a disallowed file at drop time and accepts a valid one', () => {
    renderForm();

    dropFiles(['payload.exe']);
    expect(screen.getByText(messages.upload.fileTypeRejected)).toBeInTheDocument();
    expect(screen.queryByText('payload.exe')).toBeNull();

    dropFiles(['q3.pdf']);
    expect(screen.queryByText(messages.upload.fileTypeRejected)).toBeNull();
    expect(screen.getByText('q3.pdf')).toBeInTheDocument();
    expect(
      screen.getByText(messages.upload.fileSize(4)),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: messages.upload.removeFile('q3.pdf') }),
    ).toBeInTheDocument();
  });

  it('keeps the add-time file rejection on submit instead of the generic required message', async () => {
    const postUpload = mockFetch(() => jsonResponse({}));
    renderForm();

    dropFiles(['payload.exe']);
    expect(screen.getByText(messages.upload.fileTypeRejected)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: messages.upload.submit }));

    expect(screen.getByText(messages.upload.fileTypeRejected)).toBeInTheDocument();
    expect(screen.queryByText(messages.upload.fileRequired)).toBeNull();
    expect(postUpload).not.toHaveBeenCalled();
  });

  it('shows the queued success copy once, without the raw document id', async () => {
    mockFetch((url, init) => {
      if (init?.method === 'PUT') return jsonResponse({});
      if (url.includes('/documents/')) return jsonResponse({ ingestion_state: 'ready' });
      return jsonResponse({ document_id: 'doc-1', upload_url: 'https://signed.example/put' });
    });
    renderForm();
    fillValidForm();
    dropFiles(['q3.pdf']);

    fireEvent.click(screen.getByRole('button', { name: messages.upload.submit }));

    expect(await screen.findByText(messages.upload.success)).toBeInTheDocument();
    expect(screen.getAllByText(messages.upload.success)).toHaveLength(1);
    expect(screen.queryByText(/doc-1/)).toBeNull();
  });

  it('pauses on a duplicate reported by any file and resumes from that file', async () => {
    const spy = mockFetch((url, init) => {
      if (init?.method === 'PUT') return jsonResponse({});
      if (url.includes('/documents/')) return jsonResponse({ ingestion_state: 'ready' });
      const body = JSON.parse(String(init?.body)) as { file?: string };
      if (body.file === 'b.pdf') {
        return jsonResponse({
          duplicate: true,
          suggested_document_id: 'doc-9',
          suggested_version_id: '2',
        });
      }
      return jsonResponse({
        document_id: 'doc-1',
        upload_url: 'https://signed.example/put',
      });
    });
    renderForm();
    fillValidForm();
    dropFiles(['a.pdf', 'b.pdf']);

    fireEvent.click(screen.getByRole('button', { name: messages.upload.submit }));

    expect(
      await screen.findByText(
        messages.upload.duplicateBody('b.pdf', 'Board report', '2026-Q3', '2'),
      ),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole('button', { name: messages.upload.uploadAsNew }),
    );
    expect(await screen.findByText(messages.upload.success)).toBeInTheDocument();

    const posted = spy.mock.calls
      .filter(([url]) => String(url).includes('/upload'))
      .map(([, init]) => (JSON.parse(String(init?.body)) as { file: string }).file);
    // a.pdf is registered once; the resume re-sends only the file that paused.
    expect(posted).toEqual(['a.pdf', 'b.pdf', 'b.pdf']);
  });
});
