/**
 * Single source of truth for upload file limits.
 *
 * The allowed-types copy (`messages.upload.allowedTypes`, the header subtitle)
 * and the validation defaults in the upload form are checked against these
 * values by `limits.test.ts`, so the numbers and the copy cannot drift apart.
 * This module is pure: no React, no fetch, no browser globals.
 */

/** File extensions accepted by the upload form, lowercase without the dot. */
export const ACCEPTED_EXTENSIONS = ['pdf', 'xlsx', 'xls', 'csv', 'docx'] as const;

/** Per-file size limit shown in the copy and applied when no limit arrives. */
export const MAX_FILE_SIZE_MB = 50;

/** `MAX_FILE_SIZE_MB` in bytes. */
export const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024;

/** Format a byte count the way the upload file list shows it (e.g. `12.3 MB`). */
export function formatFileSize(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
