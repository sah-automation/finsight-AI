import { describe, expect, it } from 'vitest';

import { messages } from '@/lib/messages';
import {
  ACCEPTED_EXTENSIONS,
  MAX_FILE_SIZE_MB,
  formatFileSize,
} from '@/lib/upload/limits';

describe('upload limits single source (#387)', () => {
  it('keeps the allowed-types copy in step with the accepted extensions', () => {
    const copy = messages.upload.allowedTypes.toUpperCase();
    for (const extension of ACCEPTED_EXTENSIONS) {
      expect(copy, `allowedTypes lists ${extension}`).toContain(
        extension.toUpperCase(),
      );
    }
  });

  it('keeps both size mentions in step with the 50 MB limit', () => {
    expect(messages.upload.allowedTypes).toContain(`${MAX_FILE_SIZE_MB} MB`);
    expect(messages.upload.headerSubtitle).toContain(`${MAX_FILE_SIZE_MB} MB`);
  });

  it('formats byte counts the way the file list shows them', () => {
    expect(formatFileSize(0)).toBe('0.0 MB');
    expect(formatFileSize(1024 * 1024)).toBe('1.0 MB');
    expect(formatFileSize(MAX_FILE_SIZE_MB * 1024 * 1024)).toBe('50.0 MB');
  });
});
