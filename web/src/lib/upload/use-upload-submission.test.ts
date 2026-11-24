import { renderHook, act } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { type UploadSubmissionValues, useUploadSubmission } from './use-upload-submission';

function jsonish(payload: unknown, ok = true, status = 200) {
  return {
    ok,
    status,
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  } as unknown as Response;
}

function setup(args: Partial<Parameters<typeof useUploadSubmission>[0]> = {}) {
  const postUpload = vi.fn(async (body: Record<string, unknown>) => {
    if (body.file === 'dup.pdf') {
      return jsonish({ duplicate: true, suggested_document_id: 'doc-9', suggested_version_id: '2' });
    }
    if (body.file === 'fail.pdf') {
      return jsonish({ error: 'boom' }, false, 500);
    }
    return jsonish({ document_id: 'doc-1', upload_url: 'https://signed.example/put' });
  });
  const directUpload = vi.fn(async () => {});
  const pollDocument = vi.fn(async () => null as { state: string | null; reason: string | null } | null);
  const validate = vi.fn(() => ({}));
  const onValidationError = vi.fn();
  const onUploaded = vi.fn();

  const hookArgs = {
    validate,
    onValidationError,
    postUpload,
    directUpload,
    pollDocument,
    onUploaded,
    partitionMessage: 'partition missing',
    ...args,
  };

  const { result } = renderHook(() => useUploadSubmission(hookArgs));
  return { result, postUpload, directUpload, pollDocument, validate, onValidationError, onUploaded };
}

function baseValues(overrides: Partial<UploadSubmissionValues> = {}): UploadSubmissionValues {
  return {
    uploadType: 'new',
    allowedTypes: ['new', 'update'],
    category: 'board_report',
    allowedCategories: ['board_report'],
    period: '2026-Q3',
    status: 'final',
    replaces: '',
    files: [new File(['data'], 'q3.pdf', { type: 'application/pdf' })],
    limits: { allowedExtensions: ['pdf'], maxFileSizeBytes: 50 * 1024 * 1024 },
    bypassDuplicate: false,
    userCompanyId: 'company-1',
    ...overrides,
  };
}

describe('useUploadSubmission (#387)', () => {
  it('submits a single file and reports success with the document id', async () => {
    const { result, postUpload, onUploaded } = setup();

    await act(async () => {
      await result.current.actions.submit(false, 0, baseValues());
    });

    expect(result.current.state.phase).toBe('success');
    expect(result.current.state.progress).toBe(100);
    expect(postUpload).toHaveBeenCalledTimes(1);
    const body = postUpload.mock.calls[0]![0] as Record<string, unknown>;
    expect(body.file).toBe('q3.pdf');
    expect(body.document_category).toBe('board_report');
    expect(body.period).toBe('2026-Q3');
    expect(onUploaded).toHaveBeenCalledWith('doc-1');
  });

  it('pauses on a duplicate and captures the file + category + period', async () => {
    const { result } = setup();
    const dupFile = new File(['data'], 'dup.pdf', { type: 'application/pdf' });

    await act(async () => {
      await result.current.actions.submit(false, 0, baseValues({ files: [dupFile] }));
    });

    expect(result.current.state.phase).toBe('duplicate');
    expect(result.current.state.duplicateInfo?.fileName).toBe('dup.pdf');
    expect(result.current.state.duplicateInfo?.category).toBe('board_report');
    expect(result.current.state.duplicateInfo?.period).toBe('2026-Q3');
    expect(result.current.state.duplicateInfo?.versionId).toBe('2');
    expect(result.current.state.resumeFrom).toBe(0);
    // A duplicate pause must NOT call directUpload.
    expect(result.current.state.fileProgress).toEqual([0]);
  });

  it('validates before submitting and reports field errors', async () => {
    const { result, validate, postUpload, onValidationError } = setup();
    validate.mockReturnValueOnce({ category: 'Required' });

    await act(async () => {
      await result.current.actions.submit(false, 0, baseValues());
    });

    expect(result.current.state.phase).toBe('idle');
    expect(onValidationError).toHaveBeenCalledWith({ category: 'Required' });
    expect(postUpload).not.toHaveBeenCalled();
  });

  it('reports an error state when the upload POST fails', async () => {
    const { result } = setup();
    const failFile = new File(['data'], 'fail.pdf', { type: 'application/pdf' });

    await act(async () => {
      await result.current.actions.submit(false, 0, baseValues({ files: [failFile] }));
    });

    expect(result.current.state.phase).toBe('error');
    expect(result.current.state.generalError).toBe(
      'Upload failed. Please try again.',
    );
  });
});
