import { describe, expect, it } from 'vitest';

import { messages } from '@/lib/messages';
import {
  PERIOD_RE,
  fileRejection,
  resolveDocumentId,
  validateUpload,
  type UploadFieldValues,
} from '@/lib/upload/validation';

const base: UploadFieldValues = {
  uploadType: 'new',
  allowedTypes: ['new', 'update'],
  category: 'board_report',
  allowedCategories: ['board_report', 'budget'],
  period: '2026-Q3',
  status: 'final',
  replaces: '',
  files: [{ name: 'q3-report.pdf', size: 1024 }],
  limits: { allowedExtensions: ['pdf', 'xlsx'], maxFileSizeBytes: 50 * 1024 * 1024 },
};

describe('upload validation (#387 seam)', () => {
  it('accepts a complete, valid form', () => {
    expect(validateUpload(base)).toEqual({});
  });

  it('requires a category and rejects one outside the permission list', () => {
    expect(validateUpload({ ...base, category: '' }).category).toBe(
      messages.upload.validationRequired,
    );
    expect(validateUpload({ ...base, category: 'secret' }).category).toBe(
      messages.upload.validationRequired,
    );
  });

  it('rejects a malformed period with the period hint', () => {
    expect(validateUpload({ ...base, period: '' }).period).toBe(
      messages.upload.validationRequired,
    );
    expect(validateUpload({ ...base, period: '2026-13' }).period).toBe(
      messages.upload.periodHint,
    );
    expect(validateUpload({ ...base, period: '2026Q3' }).period).toBe(
      messages.upload.periodHint,
    );
  });

  it('requires a document to replace in update mode', () => {
    expect(validateUpload({ ...base, uploadType: 'update', replaces: '' }).replaces).toBe(
      messages.upload.validationRequired,
    );
    expect(
      validateUpload({ ...base, uploadType: 'update', replaces: 'doc-1' }).replaces,
    ).toBeUndefined();
  });

  it('requires at least one file with its own copy', () => {
    expect(validateUpload({ ...base, files: [] }).file).toBe(
      messages.upload.fileRequired,
    );
  });

  it('flags a disallowed extension with the file-type message', () => {
    expect(
      validateUpload({ ...base, files: [{ name: 'payload.exe', size: 1024 }] }).file,
    ).toBe(messages.upload.fileTypeRejected);
  });

  it('flags an oversized file with the too-large message', () => {
    expect(
      validateUpload({
        ...base,
        files: [{ name: 'huge.pdf', size: 60 * 1024 * 1024 }],
      }).file,
    ).toBe(messages.upload.fileTooLarge);
  });

  it('classifies a single file for add-time rejection', () => {
    expect(fileRejection({ name: 'ok.pdf', size: 1024 }, base.limits)).toBeNull();
    expect(fileRejection({ name: 'ok.txt', size: 1024 }, base.limits)).toBe(
      'fileTypeRejected',
    );
    expect(
      fileRejection({ name: 'ok.pdf', size: 60 * 1024 * 1024 }, base.limits),
    ).toBe('fileTooLarge');
    // No configured limits: anything goes.
    expect(
      fileRejection(
        { name: 'ok.txt', size: Number.MAX_SAFE_INTEGER },
        { allowedExtensions: [], maxFileSizeBytes: Number.POSITIVE_INFINITY },
      ),
    ).toBeNull();
  });

  it('reads the document id from any response shape', () => {
    expect(resolveDocumentId({ document_id: 'doc-1' })).toBe('doc-1');
    expect(resolveDocumentId({ documentId: 'doc-2' })).toBe('doc-2');
    expect(resolveDocumentId({ id: 'doc-3' })).toBe('doc-3');
    expect(resolveDocumentId({ document_id: '  ' })).toBeNull();
    expect(resolveDocumentId({})).toBeNull();
    expect(resolveDocumentId(null)).toBeNull();
    expect(resolveDocumentId('doc-4')).toBeNull();
  });

  it('accepts only quarters and months as periods', () => {
    expect(PERIOD_RE.test('2026-Q3')).toBe(true);
    expect(PERIOD_RE.test('2026-09')).toBe(true);
    expect(PERIOD_RE.test('2026-Q5')).toBe(false);
    expect(PERIOD_RE.test('2026-13')).toBe(false);
    expect(PERIOD_RE.test('26-Q3')).toBe(false);
  });
});
