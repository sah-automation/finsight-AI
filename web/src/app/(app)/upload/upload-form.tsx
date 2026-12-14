'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InlineNotice } from '@/components/ui/inline-notice';
import { PageHeader } from '@/components/ui/page-header';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { useUploadSubmission } from '@/lib/upload/use-upload-submission';
import type { UploadSubmissionValues } from '@/lib/upload/use-upload-submission';
import type { CurrentUser } from '@/lib/auth/current-user';
import { capabilitiesFor, hasPermission } from '@/lib/auth/permissions';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { ACCEPTED_EXTENSIONS, MAX_FILE_SIZE_BYTES } from '@/lib/upload/limits';
import { fileRejection, validateUpload } from '@/lib/upload/validation';

type JsonRecord = Record<string, unknown>;

export interface UploadDocumentOption {
  id?: string | null;
  document_id?: string | null;
  documentId?: string | null;
  filename?: string | null;
  file_name?: string | null;
  name?: string | null;
  title?: string | null;
}

export interface UploadFormProps {
  user?: CurrentUser;
  permissions?: readonly string[];
  categories?: string[] | string;
  uploadTypes?: string[] | string;
  allowedFileTypes?: string[] | string;
  maxFileSizeBytes?: number | string | null;
  documents?: UploadDocumentOption[];
  initialDocuments?: UploadDocumentOption[];
  partitionMissing?: boolean;
  initialPartitionMissing?: boolean;
  partitionMessage?: string | null;
  retentionDays?: number | string | null;
  /** Opens the form on this upload type (the Documents drawer hands `update`). */
  initialUploadType?: string;
  onUploaded?: (documentId: string) => void;
}

const TERMINAL_STATES = new Set(['ready', 'needs_review', 'failed', 'rejected', 'superseded', 'deleted']);

function text(value: unknown): string | undefined {
  if (value === null || value === undefined) return undefined;
  const result = String(value).trim();
  return result || undefined;
}

function num(value: unknown): number | undefined {
  if (value === null || value === undefined || value === '') return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function asArray(value: string[] | string | undefined): string[] {
  if (Array.isArray(value)) return value.map((item) => String(item).trim()).filter(Boolean);
  if (typeof value === 'string') {
    return value
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean);
  }
  return [];
}

function idOf(record: unknown): string {
  const candidate =
    record && typeof record === 'object' ? (record as Record<string, unknown>) : {};
  return String(
    text(candidate.id ?? candidate.document_id ?? candidate.documentId) ?? 'unknown',
  );
}

function labelOf(record: unknown): string {
  const candidate =
    record && typeof record === 'object' ? (record as Record<string, unknown>) : {};
  return (
    text(candidate.filename ?? candidate.file_name ?? candidate.name ?? candidate.title) ??
    idOf(candidate)
  );
}

function normalizeIngestion(value: unknown): string {
  const raw = text(value);
  if (!raw) return 'received';
  const normalized = raw.toLowerCase().replace(/[^a-z]/g, '');
  if (normalized.includes('need') || normalized.includes('review')) return 'needs_review';
  if (normalized.includes('process')) return 'processing';
  if (normalized.includes('ready') || normalized.includes('commit')) return 'ready';
  if (normalized.includes('store')) return 'stored';
  if (normalized.includes('fail')) return 'failed';
  if (normalized.includes('reject')) return 'rejected';
  if (normalized.includes('supersede')) return 'superseded';
  if (normalized.includes('delete')) return 'deleted';
  return raw.toLowerCase().replace(/\s+/g, '_');
}

function ingestionLabel(state: string): string {
  const labels: Record<string, string> = {
    received: 'Received',
    stored: 'Stored',
    processing: 'Processing',
    ready: 'Ready',
    needs_review: 'Needs review',
    failed: 'Failed',
    rejected: 'Rejected',
    superseded: 'Superseded',
    deleted: 'Deleted',
  };
  return labels[state] ?? state.replace(/_/g, ' ');
}

function terminalState(state: string): boolean {
  return TERMINAL_STATES.has(state);
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

export function UploadForm({
  user,
  permissions,
  categories,
  uploadTypes,
  allowedFileTypes,
  maxFileSizeBytes,
  documents,
  initialDocuments,
  partitionMessage,
  initialUploadType,
  onUploaded,
}: UploadFormProps) {
  // intentionally no router navigation in this flow
  const resolvedPermissions = permissions ?? (user ? capabilitiesFor(user) : []);
  const uploadAllowed =
    hasPermission(resolvedPermissions, 'upload') || resolvedPermissions.includes('upload');

  const allowedCategories = useMemo(() => {
    const passed = asArray(categories);
    if (passed.length > 0) return passed;
    const fromUser = Object.keys(user?.category_permissions ?? {}).filter(Boolean);
    if (fromUser.length > 0) return fromUser;
    return [];
  }, [categories, user?.category_permissions]);

  const allowedTypes = useMemo(() => {
    const passed = asArray(uploadTypes);
    if (passed.length > 0) return passed.map((item) => item.toLowerCase());
    return ['new', 'update'];
  }, [uploadTypes]);

  const allowedFiles = useMemo(() => {
    const passed = asArray(allowedFileTypes);
    if (passed.length > 0) return passed.map((item) => item.toLowerCase());
    // Contract-provided values win; otherwise the single-source limits apply,
    // so validation matches the copy shown next to the drop zone.
    return [...ACCEPTED_EXTENSIONS];
  }, [allowedFileTypes]);

  const maxFileSize = useMemo(() => {
    if (maxFileSizeBytes === null || maxFileSizeBytes === undefined || maxFileSizeBytes === '')
      return MAX_FILE_SIZE_BYTES;
    const parsed = num(maxFileSizeBytes);
    return parsed ?? MAX_FILE_SIZE_BYTES;
  }, [maxFileSizeBytes]);

  const documentOptions = useMemo(() => {
    const source = documents ?? initialDocuments ?? [];
    return source.map((record) => ({ id: idOf(record), label: labelOf(record) }));
  }, [documents, initialDocuments]);

  const [uploadType, setUploadType] = useState<string>(() => {
    // §7.4: the Documents drawer's "Update document" opens this flow on Update.
    const requested = initialUploadType?.trim().toLowerCase();
    if (requested && allowedTypes.includes(requested)) return requested;
    return allowedTypes[0] ?? 'new';
  });
  const [category, setCategory] = useState<string>('');
  const [period, setPeriod] = useState<string>('');
  const [status, setStatus] = useState<string>('final');
  const [replaces, setReplaces] = useState<string>('');
  const [files, setFiles] = useState<File[]>([]);
  // A file rejected at add time (bad type / too large) must survive submit-time
  // revalidation: an empty `files` array alone shouldn't clobber it with the
  // generic "choose a file" message.
  const [fileAddRejection, setFileAddRejection] = useState<'fileTypeRejected' | 'fileTooLarge' | null>(null);
  // Form-owned errors: add-time file rejections and blur revalidation live here;
  // submit-time validation errors are written here by the hook via onValidationError.
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [dragOver, setDragOver] = useState<boolean>(false);
  const dropZoneRef = useRef<HTMLButtonElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const pollingRef = useRef<boolean>(true);

  const buildValues = useCallback(
    (): UploadSubmissionValues => ({
      uploadType,
      allowedTypes,
      category,
      allowedCategories,
      period,
      status,
      replaces,
      files,
      limits: { allowedExtensions: allowedFiles, maxFileSizeBytes: maxFileSize },
      bypassDuplicate: false,
      userCompanyId: user?.company_id,
    }),
    [uploadType, allowedTypes, category, allowedCategories, period, status, replaces, files, allowedFiles, maxFileSize, user?.company_id],
  );

  const validate = useCallback(() => {
    const next = validateUpload(buildValues());
    // Keep an add-time file rejection (bad type / too large) rather than
    // clobbering it with the generic "choose a file" message when the rejected
    // file leaves `files` empty.
    if (files.length === 0 && fileAddRejection) {
      next.file = messages.upload[fileAddRejection];
    }
    setErrors(next);
    return next;
  }, [buildValues, files, fileAddRejection]);

  const directUpload = useCallback(
    async (
      fileToUpload: File,
      url: string,
      onProgress: (value: number) => void,
      signedHeaders?: Record<string, string>,
    ) => {
      onProgress(10);
      const headers: Record<string, string> = { ...(signedHeaders ?? {}) };
      // Preserve signed Content-Type when present; only fall back to the file type.
      if (!headers['Content-Type'] && !headers['content-type'] && fileToUpload.type) {
        headers['Content-Type'] = fileToUpload.type;
      }
      const response = await fetch(url, {
        method: 'PUT',
        body: fileToUpload,
        headers: Object.keys(headers).length > 0 ? headers : undefined,
        cache: 'no-store',
      });
      if (!response.ok) throw new Error('direct_upload_failed');
      onProgress(100);
    },
    [],
  );

  const pollDocument = useCallback(async (documentId: string) => {
    for (let attempt = 0; attempt < 6; attempt += 1) {
      if (!pollingRef.current) return null;
      await delay(attempt === 0 ? 0 : 300);
      if (!pollingRef.current) return null;
      try {
        const response = await fetch(
          `${API_BASE_PATH}/documents/${encodeURIComponent(documentId)}${user?.company_id ? `?company_id=${encodeURIComponent(user.company_id)}` : ''}`,
          {
            method: 'GET',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { Accept: 'application/json' },
          },
        );
        if (response.ok) {
          const payload = (await response.json().catch(() => null)) as unknown;
          const record =
            payload && typeof payload === 'object' && !Array.isArray(payload)
              ? (payload as JsonRecord)
              : Array.isArray(payload)
                ? (payload[0] as JsonRecord)
                : null;
          const ingestionStateValue = normalizeIngestion(
            record?.ingestion_state ??
              record?.ingestionState ??
              record?.state ??
              record?.status,
          );
          const reason =
            text(
              record?.reason ??
                record?.review_reason ??
                record?.needs_review_reason ??
                record?.scan_reason ??
                record?.rejection_reason,
            ) ?? null;
          if (terminalState(ingestionStateValue)) return { state: ingestionStateValue, reason };
        }
      } catch {
        // keep polling
      }
    }
    return null;
  }, [user]);

  const { state, actions } = useUploadSubmission({
    validate,
    onValidationError: setErrors,
    postUpload: async (body) => {
      const response = await fetch(`${API_BASE_PATH}/upload`, {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(body),
      });
      return {
        ok: response.ok,
        status: response.status,
        json: async () => response.json(),
        text: async () => response.text(),
      };
    },
    directUpload,
    pollDocument,
    onUploaded,
    partitionMessage:
      text(partitionMessage) ?? messages.upload.partitionMissing,
  });

  useEffect(() => {
    pollingRef.current = true;
    return () => {
      pollingRef.current = false;
    };
  }, []);

  function handleUpdateExisting() {
    if (state.duplicateInfo?.documentId) setReplaces(state.duplicateInfo.documentId);
    setUploadType('update');
    actions.uploadAnyway();
  }

  function handleUploadAnyway() {
    actions.uploadAnyway();
    void actions.submit(true, state.resumeFrom, buildValues());
  }

  const handleFieldBlur = () => {
    // Revalidate touched fields.
    setErrors(validate());
  };

  /**
   * Add dropped/picked files, rejecting any that fail the limits at add time
   * so an unusable file never sits in the list waiting for submit to complain.
   */
  const addFiles = useCallback(
    (added: readonly File[]) => {
      const accepted: File[] = [];
      let rejection: 'fileTypeRejected' | 'fileTooLarge' | null = null;
      for (const file of added) {
        const reason = fileRejection(file, {
          allowedExtensions: allowedFiles,
          maxFileSizeBytes: maxFileSize,
        });
        if (reason) {
          rejection ??= reason;
        } else {
          accepted.push(file);
        }
      }
      setFiles((prev) => [...prev, ...accepted]);
      setFileAddRejection(rejection);
      setErrors((prev) => {
        const next = { ...prev };
        if (rejection) {
          next.file = messages.upload[rejection];
        } else {
          delete next.file;
        }
        return next;
      });
    },
    [allowedFiles, maxFileSize],
  );

  const removeFileAt = (index: number) => {
    setFiles((prev) => prev.filter((_, idx) => idx !== index));
    setFileAddRejection(null);
    setErrors((prev) => {
      const next = { ...prev };
      delete next.file;
      return next;
    });
  };

  const handleDropZoneClick = () => {
    fileInputRef.current?.click();
  };

  const handleDragEnter = (event: React.DragEvent) => {
    event.preventDefault();
    setDragOver(true);
  };

  const handleDragOver = (event: React.DragEvent) => {
    event.preventDefault();
    setDragOver(true);
  };

  const handleDragLeave = () => {
    setDragOver(false);
  };

  const handleDrop = (event: React.DragEvent) => {
    event.preventDefault();
    setDragOver(false);
    addFiles([...(event.dataTransfer.files ?? [])]);
  };

  const handleFileInputChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    addFiles([...(event.target.files ?? [])]);
    event.target.value = '';
  };

  if (state.partitionMissing) {
    return (
      <div className="space-y-6">
        <PageHeader
          title={messages.navigation.upload}
          description={messages.upload.partitionMissing}
        />
        <div className="mx-auto max-w-[640px]">
          <div
            className="flex items-start gap-3 rounded-md border border-warning-border bg-warning-subtle p-4 text-sm text-warning"
            role="alert"
          >
            <span>{state.partitionMsg}</span>
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <a
              href="/documents"
              className="inline-flex min-h-11 shell:min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60 hover:bg-subtle"
            >
              {messages.upload.backToDocuments}
            </a>
          </div>
        </div>
      </div>
    );
  }

  if (!uploadAllowed) {
    return (
      <div className="space-y-6">
        <PageHeader title={messages.navigation.upload} />
        <EmptyState title={messages.permission.denied} />
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="border-b border-line bg-surface px-4 py-3 shell:px-6 shell:py-4">
        <h1 className="text-[18px] leading-[26px] font-semibold text-primary">
          {messages.upload.title}
        </h1>
        <p className="mt-0.5 text-xs text-muted">{messages.upload.headerSubtitle}</p>
      </header>

      <div className="flex-1 overflow-auto px-4 py-4 shell:px-6 shell:py-6">
        <div className="mx-auto flex max-w-[640px] flex-col gap-6">

      {state.generalError ? (
        <InlineNotice tone="error">
          <span>{state.generalError}</span>
        </InlineNotice>
      ) : null}

      {state.duplicateInfo ? (
        <div
          className="flex flex-col gap-3 rounded-md border border-warning-border bg-warning-subtle p-4"
          role="alert"
        >
          <div className="flex items-center gap-2 font-semibold text-warning">
            <svg
              className="size-5 shrink-0"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 9v4M12 17h.01" />
              <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
            </svg>
            {messages.upload.duplicateTitle}
          </div>
          <p className="text-sm text-primary">
            {state.duplicateInfo.documentId ? (
              messages.upload.duplicateBody(
                state.duplicateInfo.fileName ?? messages.upload.file,
                messages.upload.categoryDisplayName(state.duplicateInfo.category ?? category),
                state.duplicateInfo.period ?? period,
                state.duplicateInfo.versionId ?? null,
              )
            ) : (
              messages.upload.duplicateTitle
            )}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="primary"
              onClick={handleUpdateExisting}
            >
              {messages.upload.updateExisting}
            </Button>
            <Button type="button" variant="secondary" onClick={handleUploadAnyway}>
              {messages.upload.uploadAsNew}
            </Button>
          </div>
        </div>
      ) : null}

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void actions.submit(state.bypassDuplicate, state.resumeFrom, buildValues());
        }}
        noValidate
        className="mx-auto flex max-w-[640px] flex-col gap-5 rounded-lg border border-line bg-surface p-6 max-sm:p-4"
      >
        <div className="flex flex-col gap-1.5">
          <SegmentedControl
            label={messages.upload.uploadType}
            labelId="upload-type-label"
            name="upload-type"
            options={allowedTypes.map((type) => ({
              value: type,
              label:
                type.toLowerCase() === 'new'
                  ? messages.upload.new
                  : messages.upload.update,
            }))}
            value={uploadType}
            onChange={(next) => setUploadType(next)}
            error={errors.uploadType}
            maxW="max-w-[280px]"
          />
        </div>

        {uploadType.toLowerCase() === 'update' ? (
          <div className="flex flex-col gap-1.5">
            <label className="text-sm font-medium text-primary" htmlFor="replaces">
              {messages.upload.replaces}
            </label>
            <input
              id="replaces"
              list="docs"
              value={replaces}
              onChange={(event) => setReplaces(event.target.value)}
              onBlur={handleFieldBlur}
              className="h-11 shell:h-10 w-full rounded-md border border-line-strong bg-surface px-3 text-base shell:text-sm text-primary placeholder:text-muted"
              placeholder={messages.upload.replacesPlaceholder}
              autoComplete="off"
            />
            <datalist id="docs">
              {documentOptions.map((option) => (
                <option key={option.id} value={option.label}>
                  {option.label}
                </option>
              ))}
            </datalist>
            <span className="text-xs text-muted">
              {messages.upload.replacesHint}
            </span>
            {errors.replaces ? (
              <p className="text-xs text-negative">{errors.replaces}</p>
            ) : null}
          </div>
        ) : null}

        <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
          <div className="flex flex-col gap-1.5">
            <label className="text-sm font-medium text-primary" htmlFor="category">
              {messages.upload.category}
            </label>
            <select
              id="category"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              onBlur={handleFieldBlur}
              className="appearance-auto h-11 shell:h-10 w-full rounded-md border border-line-strong bg-surface px-3 text-base shell:text-sm text-primary"
            >
              <option value="">{messages.upload.categoryPlaceholder}</option>
              {allowedCategories.map((item) => (
                <option key={item} value={item}>
                  {messages.upload.categoryDisplayName(item)}
                </option>
              ))}
            </select>
            {errors.category ? (
              <p className="text-xs text-negative">{errors.category}</p>
            ) : null}
          </div>
          <div className="flex flex-col gap-1.5">
            <label className="text-sm font-medium text-primary" htmlFor="period">
              {messages.upload.period}
            </label>
            <input
              id="period"
              type="text"
              value={period}
              placeholder={messages.upload.periodHint}
              onChange={(event) => setPeriod(event.target.value)}
              onBlur={handleFieldBlur}
              className="h-11 shell:h-10 w-full rounded-md border border-line-strong bg-surface px-3 text-base shell:text-sm text-primary placeholder:text-muted focus-visible:border-focus focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            />
            <span className="text-xs text-muted">
              {messages.upload.periodHelper}
            </span>
            {errors.period ? (
              <p className="text-xs text-negative">{errors.period}</p>
            ) : null}
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <SegmentedControl
            label={messages.upload.status}
            labelId="status-label"
            name="status"
            options={[
              { value: 'draft', label: messages.upload.draft },
              { value: 'final', label: messages.upload.final },
            ]}
            value={status}
            onChange={(next) => setStatus(next)}
            error={errors.status}
            maxW="max-w-[240px]"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium text-primary">{messages.upload.file}</span>
          <button
            type="button"
            ref={dropZoneRef}
            onClick={handleDropZoneClick}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragEnter={handleDragEnter}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            className={`flex cursor-pointer flex-col items-center rounded-md border-[1.5px] border-dashed p-6 text-center transition-colors duration-150 hover:border-accent hover:bg-accent-subtle ${
              dragOver
                ? 'border-accent bg-accent-subtle'
                : 'border-line-strong bg-canvas text-secondary'
            }`}
          >
            <svg
              className="mb-2 size-6 shrink-0"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />
            </svg>
            <div className="text-sm">
              <b className="font-medium text-primary">{messages.upload.dragFilesHere}</b>
              <span className="text-secondary">{messages.upload.orChooseFiles}</span>
            </div>
            <p className="mt-1 text-xs text-secondary">
              {messages.upload.allowedTypes}
            </p>
          </button>
          <input
            ref={fileInputRef}
            type="file"
            id="file"
            multiple
            accept={allowedFiles.map((ext) => `.${ext}`).join(',')}
            onChange={handleFileInputChange}
            className="sr-only"
            aria-label={messages.upload.file}
          />
          {errors.file ? (
            <p className="text-xs text-negative">{errors.file}</p>
          ) : null}
          {files.length > 0 ? (
            <ul className="list-none p-0 flex flex-col gap-2">
              {files.map((f, i) => {
                const sizeLabel = messages.upload.fileSize(f.size);
                const p = state.fileProgress[i] ?? 0;
                return (
                  <li
                    key={`${f.name}-${i}-${f.size}`}
                    className="grid grid-cols-[auto_minmax(0,1fr)_auto] gap-3 items-center rounded-md border border-line bg-surface p-3"
                  >
                    <div className="flex-none">
                      <svg
                        className="size-5 shrink-0"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.5"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden="true"
                      >
                        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
                        <path d="M14 3v5h5" />
                        <path d="M9 13h6" />
                        <path d="M9 17h6" />
                      </svg>
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-primary truncate" title={f.name}>
                        {f.name}
                      </div>
                      <div className="text-xs text-secondary">{sizeLabel}</div>
                      {p > 0 && p < 100 ? (
                        <div
                          className="h-1 w-full overflow-hidden rounded-[2px] bg-subtle mt-1.5"
                        >
                          <div
                            className="h-full bg-accent transition-all duration-150"
                            style={{
                              width: `${Math.max(0, Math.min(100, p))}%`,
                            }}
                          />
                        </div>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      className="size-8 rounded-md flex items-center justify-center text-secondary hover:bg-subtle transition-colors duration-150"
                      onClick={() => removeFileAt(i)}
                      aria-label={messages.upload.removeFile(f.name)}
                    >
                      <svg
                        className="size-4 shrink-0"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.5"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden="true"
                      >
                        <path d="M6 6l12 12" />
                        <path d="M18 6 6 18" />
                      </svg>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </div>

        {(state.phase === 'submitting' || state.phase === 'uploading' || state.phase === 'checking') ? (
          <div className="space-y-2">
            <div
              role="progressbar"
              aria-label={messages.upload.progressLabel}
              aria-valuenow={state.progress}
              aria-valuemin={0}
              aria-valuemax={100}
              className="h-2 w-full overflow-hidden rounded-full bg-subtle"
            >
              <div
                className="h-full bg-accent transition-all duration-150"
                style={{
                  width: `${Math.max(0, Math.min(100, state.progress))}%`,
                }}
              />
            </div>
            <p className="text-sm text-secondary">
              {state.phase === 'checking'
                ? messages.upload.checkingFile
                : state.phase === 'uploading'
                  ? `${messages.upload.uploading} ${state.progress}%`
                  : messages.upload.loading}
            </p>
          </div>
        ) : null}

        {state.phase === 'checking' ? (
          <p className="text-sm text-secondary" role="status">
            {messages.upload.checkingFile}
          </p>
        ) : null}

        {state.ingestionState ? (
          <p className="text-sm text-secondary" role="status">
            {ingestionLabel(state.ingestionState)}
            {state.ingestionState === 'needs_review'
              ? ` - ${messages.results.needsReview}${state.ingestionReason ? `: ${state.ingestionReason}` : ''}`
              : state.ingestionReason
                ? ` - ${state.ingestionReason}`
                : ''}
          </p>
        ) : null}

        <div className="flex justify-end gap-2">
          <a
            href="/documents"
            className="inline-flex min-h-11 shell:min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60 hover:bg-subtle"
          >
            {messages.upload.cancel}
          </a>
          <Button
            type="submit"
            variant="primary"
            className="shell:min-h-9"
            disabled={
              state.phase === 'submitting' ||
              state.phase === 'uploading' ||
              state.phase === 'checking' ||
              state.phase === 'duplicate'
            }
          >
            {state.phase === 'submitting'
              ? messages.upload.loading
              : state.phase === 'uploading'
                ? messages.upload.uploading
                : state.phase === 'checking'
                  ? messages.upload.checkingFile
                  : messages.upload.submit}
          </Button>
        </div>
      </form>

      {state.phase === 'success' ? (
        <div className="flex flex-col gap-3">
          <div
            className="flex items-start gap-3 rounded-md p-3 border border-info-border bg-info-subtle text-sm text-info"
            role="status"
          >
            <svg
              className="size-4 shrink-0 mt-0.5"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="m5 12 5 5 9-10" />
            </svg>
            <span>{messages.upload.success}</span>
          </div>
          <div className="flex justify-end gap-2">
            <a
              href="/documents"
              className="inline-flex min-h-11 shell:min-h-9 items-center justify-center gap-2 rounded-md border border-inverse bg-inverse text-inverse-text px-4 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus hover:opacity-90"
            >
              {messages.upload.viewInDocuments}
            </a>
          </div>
        </div>
      ) : null}

      {state.phase === 'error' ? (
        <InlineNotice tone="error">
          <span>{state.generalError ?? messages.upload.error}</span>
        </InlineNotice>
      ) : null}

      {state.resultDocumentId && state.phase === 'success' && state.ingestionState === 'needs_review' ? (
        <InlineNotice tone="warning">
          <span>{messages.results.needsReview}</span>
        </InlineNotice>
      ) : null}
        </div>
      </div>
    </div>
  );
}

export default UploadForm;

export {
  UploadForm as UploadScreen,
  UploadForm as UploadFlow,
  UploadForm as UploadPageClient,
  UploadForm as UploadClient,
  UploadForm as UploadView,
  UploadForm as UploadScreenComponent,
};
