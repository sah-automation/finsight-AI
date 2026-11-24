import { messages } from '@/lib/messages';

/**
 * Upload form validation, kept pure and separate from the React form so the
 * rules can be tested directly. No React, no fetch, no browser globals.
 */

/** Accepted period shapes: a quarter (`2026-Q3`) or a month (`2026-01`…`2026-12`). */
export const PERIOD_RE = /^\d{4}-(?:Q[1-4]|0[1-9]|1[0-2])$/;

export interface FileLimits {
  /** Lowercase extensions without the dot; empty means any type is accepted. */
  allowedExtensions: readonly string[];
  /** Byte ceiling; `Infinity` means no ceiling. */
  maxFileSizeBytes: number;
}

export type FileRejection = 'fileTypeRejected' | 'fileTooLarge';

/** Classify why a single file would be rejected, or `null` when it is fine. */
export function fileRejection(
  file: { name: string; size: number },
  limits: FileLimits,
): FileRejection | null {
  const extension = file.name.split('.').pop()?.toLowerCase() ?? '';
  if (
    limits.allowedExtensions.length > 0 &&
    !limits.allowedExtensions.includes(extension)
  ) {
    return 'fileTypeRejected';
  }
  if (file.size > limits.maxFileSizeBytes) return 'fileTooLarge';
  return null;
}

export interface UploadFieldValues {
  uploadType: string;
  allowedTypes: readonly string[];
  category: string;
  allowedCategories: readonly string[];
  period: string;
  status: string;
  replaces: string;
  files: readonly { name: string; size: number }[];
  limits: FileLimits;
}

/**
 * Validate every field of the upload form. Returns a map of field name to the
 * approved message; an empty object means the form is valid.
 */
export function validateUpload(values: UploadFieldValues): Record<string, string> {
  const next: Record<string, string> = {};

  if (!values.uploadType || !values.allowedTypes.includes(values.uploadType.toLowerCase())) {
    next.uploadType = messages.upload.validationRequired;
  }

  if (!values.category) {
    next.category = messages.upload.validationRequired;
  } else if (
    values.allowedCategories.length > 0 &&
    !values.allowedCategories.includes(values.category)
  ) {
    next.category = messages.upload.validationRequired;
  }

  if (!values.period) {
    next.period = messages.upload.validationRequired;
  } else if (!PERIOD_RE.test(values.period)) {
    next.period = messages.upload.periodHint;
  }

  if (!values.status) {
    next.status = messages.upload.validationRequired;
  } else if (!['draft', 'final'].includes(values.status.toLowerCase())) {
    next.status = messages.upload.validationRequired;
  }

  if (values.uploadType.toLowerCase() === 'update' && !values.replaces) {
    next.replaces = messages.upload.validationRequired;
  }

  if (values.files.length === 0) {
    next.file = messages.upload.fileRequired;
  } else {
    const badFile = values.files.find((file) => fileRejection(file, values.limits));
    if (badFile) {
      const rejection = fileRejection(badFile, values.limits);
      next.file =
        rejection === 'fileTooLarge'
          ? messages.upload.fileTooLarge
          : messages.upload.fileTypeRejected;
    }
  }

  return next;
}

/**
 * Read the document id out of an upload response in any of the shapes the
 * backend returns (`document_id`, `documentId`, `id`), or `null` when absent.
 */
export function resolveDocumentId(record: unknown): string | null {
  if (!record || typeof record !== 'object' || Array.isArray(record)) return null;
  const candidate = record as Record<string, unknown>;
  const value = candidate.document_id ?? candidate.documentId ?? candidate.id;
  if (value === null || value === undefined) return null;
  const trimmed = String(value).trim();
  return trimmed || null;
}
