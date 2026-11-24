'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';


import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InlineNotice } from '@/components/ui/inline-notice';
import { PageHeader } from '@/components/ui/page-header';
import { cn } from '@/lib/cn';
import type { CurrentUser } from '@/lib/auth/current-user';
import { capabilitiesFor, hasPermission } from '@/lib/auth/permissions';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { ACCEPTED_EXTENSIONS, MAX_FILE_SIZE_BYTES } from '@/lib/upload/limits';
import {
  fileRejection,
  resolveDocumentId,
  validateUpload,
} from '@/lib/upload/validation';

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

function isPartitionError(status: number, body: unknown): boolean {
  if (status === 409) return true;
  const record = body && typeof body === 'object' ? (body as JsonRecord) : {};
  const detail = text(record.detail ?? record.message ?? record.error);
  return Boolean(detail && /partition/i.test(detail));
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
  partitionMissing: partitionMissingProp,
  initialPartitionMissing,
  partitionMessage,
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

  const [uploadType, setUploadType] = useState<string>(allowedTypes[0] ?? 'new');
  const [category, setCategory] = useState<string>('');
  const [period, setPeriod] = useState<string>('');
  const [status, setStatus] = useState<string>('final');
  const [replaces, setReplaces] = useState<string>('');
  const [files, setFiles] = useState<File[]>([]);
  const [fileProgress, setFileProgress] = useState<number[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [phase, setPhase] = useState<
    'idle' | 'submitting' | 'duplicate' | 'uploading' | 'checking' | 'success' | 'error'
  >('idle');
  const [progress, setProgress] = useState<number>(0);
  const [duplicateInfo, setDuplicateInfo] = useState<{
    documentId?: string;
    versionId?: string;
    fileName?: string;
    category?: string;
    period?: string;
  } | null>(null);
  // Index of the file that paused the flow on a duplicate: a resume re-sends
  // only that file and the ones after it, never the ones already registered.
  const [resumeFrom, setResumeFrom] = useState<number>(0);
  const [partitionMissing, setPartitionMissing] = useState<boolean>(
    Boolean(partitionMissingProp ?? initialPartitionMissing),
  );
  const [partitionMsg, setPartitionMsg] = useState<string>(
    text(partitionMessage) ??
      messages.upload.partitionMissing,
  );
  const [bypassDuplicate, setBypassDuplicate] = useState<boolean>(false);
  const [ingestionState, setIngestionState] = useState<string | null>(null);
  const [ingestionReason, setIngestionReason] = useState<string | null>(null);
  const [resultDocumentId, setResultDocumentId] = useState<string | null>(null);
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState<boolean>(false);
  const dropZoneRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const pollingRef = useRef<boolean>(true);

  useEffect(() => {
    pollingRef.current = true;
    return () => {
      pollingRef.current = false;
    };
  }, []);

  const validate = useCallback(
    () =>
      validateUpload({
        uploadType,
        allowedTypes,
        category,
        allowedCategories,
        period,
        status,
        replaces,
        files,
        limits: { allowedExtensions: allowedFiles, maxFileSizeBytes: maxFileSize },
      }),
    [
      allowedCategories,
      allowedFiles,
      allowedTypes,
      category,
      files,
      maxFileSize,
      period,
      replaces,
      status,
      uploadType,
    ],
  );

  const terminalState = (state: string) => TERMINAL_STATES.has(state);

  const safeJson = useCallback(async (response: Response): Promise<unknown> => {
    try {
      return await response.json();
    } catch {
      try {
        const textValue = await response.text();
        return textValue ? { detail: textValue } : null;
      } catch {
        return null;
      }
    }
  }, []);

  const readBody = useCallback(async (response: Response): Promise<unknown> => {
    try {
      const clone = response.clone();
      return await clone.json();
    } catch {
      try {
        return await response.clone().text();
      } catch {
        return null;
      }
    }
  }, []);

  const directUpload = useCallback(
    async (fileToUpload: File, url: string, onProgress: (value: number) => void) => {
      onProgress(10);
      const response = await fetch(url, {
        method: 'PUT',
        body: fileToUpload,
        headers: fileToUpload.type ? { 'Content-Type': fileToUpload.type } : undefined,
        cache: 'no-store',
      });
      if (!response.ok) throw new Error('direct_upload_failed');
      onProgress(100);
    },
    [],
  );

  const pollDocument = useCallback(async (documentId: string) => {
    for (let attempt = 0; attempt < 6; attempt += 1) {
      if (!pollingRef.current) return;
      await delay(attempt === 0 ? 0 : 300);
      if (!pollingRef.current) return;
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
          const state = normalizeIngestion(
            record?.ingestion_state ??
              record?.ingestionState ??
              record?.state ??
              record?.status,
          );
          setIngestionState(state);
          setIngestionReason(
            text(
              record?.reason ??
                record?.review_reason ??
                record?.needs_review_reason ??
                record?.scan_reason ??
                record?.rejection_reason,
            ) ?? null,
          );
          if (terminalState(state)) return;
        }
      } catch {
        // keep polling
      }
    }
  }, [user?.company_id]);

  const fetchUpload = useCallback(
    async (forceBypass: boolean, from: number) => {
      const nextErrors = validate();
      setErrors(nextErrors);
      if (Object.keys(nextErrors).length > 0) return;
      if (partitionMissing) return;

      setGeneralError(null);
      setPhase('submitting');
      setProgress((from / Math.max(1, files.length)) * 100);
      setFileProgress(files.map((_, idx) => (idx < from ? 100 : 0)));

      try {
        let firstDocumentId: string | null = null;

        for (let i = from; i < files.length; i++) {
          const f = files[i];
          if (!f) continue;

          const body: JsonRecord = {
            company_id: user?.company_id,
            document_category: category,
            period,
            status: status.toLowerCase(),
            upload_type: uploadType.toLowerCase(),
            file: f.name,
          };
          if (uploadType.toLowerCase() === 'update' && replaces) {
            body.replaces_document_id = replaces;
          }
          if (forceBypass || bypassDuplicate) {
            body.skip_duplicate = true;
            body.force_new = true;
          }

          const response = await fetch(`${API_BASE_PATH}/upload`, {
            method: 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
            body: JSON.stringify(body),
          });

          if (isPartitionError(response.status, await readBody(response))) {
            const resultBody = await safeJson(response);
            setPartitionMissing(true);
            setPartitionMsg(
              text((resultBody as JsonRecord)?.detail ?? (resultBody as JsonRecord)?.message) ??
                messages.upload.partitionMissing,
            );
            setPhase('idle');
            return;
          }

          const payload = await safeJson(response);
          if (!response.ok) {
            throw new Error('upload_failed');
          }

          const record = (payload ?? {}) as JsonRecord;
          if (record.partition_missing === true || record.partitionMissing === true) {
            setPartitionMissing(true);
            setPartitionMsg(
              text(record.detail ?? record.message ?? record.partition_message) ??
                messages.upload.partitionMissing,
            );
            setPhase('idle');
            return;
          }

          // Duplicate check on every file: a duplicate reported by any file
          // pauses the flow, capturing which file (with its category and
          // period) tripped it so the prompt can say so.
          const duplicate =
            Boolean(record.duplicate ?? record.is_duplicate ?? record.suggest_update) &&
            uploadType.toLowerCase() === 'new';

          if (duplicate && !forceBypass && !bypassDuplicate) {
            setDuplicateInfo({
              documentId: text(record.suggested_document_id ?? record.document_id),
              versionId: text(record.suggested_version_id),
              fileName: f.name,
              category,
              period,
            });
            setResumeFrom(i);
            setPhase('duplicate');
            return;
          }

          const documentId = resolveDocumentId(record);
          if (i === from) {
            firstDocumentId = documentId;
            if (documentId) setResultDocumentId(documentId);
          }

          const uploadUrl = text(
            record.upload_url ??
              record.presigned_url ??
              record.url ??
              record.link ??
              (typeof record.upload_url === 'object' ? undefined : undefined),
          );
          const presignedObject =
            record.upload_url && typeof record.upload_url === 'object'
              ? (record.upload_url as JsonRecord)
              : record.presigned_url && typeof record.presigned_url === 'object'
                ? (record.presigned_url as JsonRecord)
                : null;
          const resolvedUrl = uploadUrl ?? text(presignedObject?.url ?? presignedObject?.href ?? presignedObject?.upload_url);

          // Upload this file, reporting per-file progress.
          setPhase('uploading');
          setFileProgress((prev) => {
            const next = [...prev];
            next[i] = 10;
            return next;
          });
          if (f && resolvedUrl) {
            await directUpload(f, resolvedUrl, (value) => {
              setFileProgress((prev) => {
                const next = [...prev];
                next[i] = value;
                return next;
              });
              setProgress(((i + value / 100) / files.length) * 100);
            });
          }
          setFileProgress((prev) => {
            const next = [...prev];
            next[i] = 100;
            return next;
          });

          // Poll the document's ingestion state after each file lands.
          setPhase('checking');
          setIngestionState('processing');
          const docId = i === from ? firstDocumentId : documentId;
          if (docId) {
            await pollDocument(docId);
          } else {
            await delay(300);
            setIngestionState('ready');
          }
        }

        setProgress(100);
        setPhase('success');
        setResumeFrom(0);
        const finalDocumentId = firstDocumentId ?? resultDocumentId;
        if (finalDocumentId && onUploaded) onUploaded(finalDocumentId);
      } catch {
        setPhase('error');
        setGeneralError(messages.upload.error);
      }
    },
    [
      bypassDuplicate,
      category,
      files,
      partitionMissing,
      period,
      replaces,
      resultDocumentId,
      status,
      uploadType,
      user,
      validate,
      onUploaded,
      directUpload,
      pollDocument,
      safeJson,
      readBody,
    ],
  );

  function handleUpdateExisting() {
    if (duplicateInfo?.documentId) setReplaces(duplicateInfo.documentId);
    setUploadType('update');
    setBypassDuplicate(true);
    setDuplicateInfo(null);
    setPhase('idle');
  }

  function handleUploadAnyway() {
    setBypassDuplicate(true);
    setDuplicateInfo(null);
    setPhase('idle');
    // Resume from the file that paused the flow: the files before it are
    // already registered and must not be sent a second time.
    void fetchUpload(true, resumeFrom);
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
      setResumeFrom(0);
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
    setResumeFrom(0);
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

  if (partitionMissing) {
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
            <span>{partitionMsg}</span>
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

      {generalError ? (
        <InlineNotice tone="error">
          <span>{generalError}</span>
        </InlineNotice>
      ) : null}

      {duplicateInfo ? (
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
            {duplicateInfo.documentId ? (
              messages.upload.duplicateBody(
                duplicateInfo.fileName ?? messages.upload.file,
                messages.upload.categoryDisplayName(duplicateInfo.category ?? category),
                duplicateInfo.period ?? period,
                duplicateInfo.versionId ?? null,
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
          void fetchUpload(bypassDuplicate, resumeFrom);
        }}
        noValidate
        className="mx-auto flex max-w-[640px] flex-col gap-5 rounded-lg border border-line bg-surface p-6 max-sm:p-4"
      >
        <div className="flex flex-col gap-1.5">
          <span id="upload-type-label" className="text-sm font-medium text-primary">
            {messages.upload.uploadType}
          </span>
          <div
            role="radiogroup"
            className="grid grid-cols-2 rounded-md bg-subtle p-[3px] gap-[3px] max-w-[280px]"
            aria-labelledby="upload-type-label"
          >
            {allowedTypes.map((type) => (
              <label
                key={type}
                className={cn(
                  'flex items-center justify-center rounded-[6px] py-[7px] cursor-pointer transition-colors duration-150 text-sm font-medium',
                  uploadType.toLowerCase() === type.toLowerCase()
                    ? 'bg-surface text-primary shadow-[0_0_0_1px_var(--border-subtle)]'
                    : 'text-secondary',
                )}
              >
                <input
                  type="radio"
                  name="upload-type"
                  value={type}
                  checked={uploadType.toLowerCase() === type.toLowerCase()}
                  onChange={() => setUploadType(type)}
                  className="sr-only"
                />
                {type.toLowerCase() === 'new' ? messages.upload.new : messages.upload.update}
              </label>
            ))}
          </div>
          {errors.uploadType ? (
            <p className="text-xs text-negative">{errors.uploadType}</p>
          ) : null}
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
          <span id="status-label" className="text-sm font-medium text-primary">
            {messages.upload.status}
          </span>
          <div
            role="radiogroup"
            className="grid grid-cols-2 rounded-md bg-subtle p-[3px] gap-[3px] max-w-[240px]"
            aria-labelledby="status-label"
          >
            {['draft', 'final'].map((statusValue) => {
              const label =
                statusValue === 'draft' ? messages.upload.draft : messages.upload.final;
              return (
                <label
                  key={statusValue}
                  className={cn(
                    'flex items-center justify-center rounded-[6px] py-[7px] cursor-pointer transition-colors duration-150 text-sm font-medium',
                    status.toLowerCase() === statusValue
                      ? 'bg-surface text-primary shadow-[0_0_0_1px_var(--border-subtle)]'
                      : 'text-secondary',
                  )}
                >
                  <input
                    type="radio"
                    name="status"
                    value={statusValue}
                    checked={status.toLowerCase() === statusValue}
                    onChange={() => setStatus(statusValue)}
                    className="sr-only"
                  />
                  {label}
                </label>
              );
            })}
          </div>
          {errors.status ? (
            <p className="text-xs text-negative">{errors.status}</p>
          ) : null}
        </div>

        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium text-primary">{messages.upload.file}</span>
          <div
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
            role="button"
            tabIndex={0}
            aria-label={messages.upload.chooseFiles}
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
          </div>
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
                const p = fileProgress[i] ?? 0;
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
                          className="h-[4px] w-full overflow-hidden rounded-[2px] bg-subtle mt-1.5"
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
                      className="w-[32px] h-[32px] rounded-md flex items-center justify-center text-secondary hover:bg-subtle transition-colors duration-150"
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

        {(phase === 'submitting' || phase === 'uploading' || phase === 'checking') ? (
          <div className="space-y-2">
            <div
              role="progressbar"
              aria-label={messages.upload.progressLabel}
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
              className="h-2 w-full overflow-hidden rounded-full bg-subtle"
            >
              <div
                className="h-full bg-accent transition-all duration-150"
                style={{
                  width: `${Math.max(0, Math.min(100, progress))}%`,
                }}
              />
            </div>
            <p className="text-sm text-secondary">
              {phase === 'checking'
                ? messages.upload.checkingFile
                : phase === 'uploading'
                  ? `${messages.upload.uploading} ${progress}%`
                  : messages.upload.loading}
            </p>
          </div>
        ) : null}

        {phase === 'checking' ? (
          <p className="text-sm text-secondary" role="status">
            {messages.upload.checkingFile}
          </p>
        ) : null}

        {ingestionState ? (
          <p className="text-sm text-secondary" role="status">
            {ingestionLabel(ingestionState)}
            {ingestionState === 'needs_review'
              ? ` - ${messages.results.needsReview}${ingestionReason ? `: ${ingestionReason}` : ''}`
              : ingestionReason
                ? ` - ${ingestionReason}`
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
              phase === 'submitting' ||
              phase === 'uploading' ||
              phase === 'checking' ||
              phase === 'duplicate'
            }
          >
            {phase === 'submitting'
              ? messages.upload.loading
              : phase === 'uploading'
                ? messages.upload.uploading
                : phase === 'checking'
                  ? messages.upload.checkingFile
                  : messages.upload.submit}
          </Button>
        </div>
      </form>

      {phase === 'success' ? (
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

      {phase === 'error' ? (
        <InlineNotice tone="error">
          <span>{generalError ?? messages.upload.error}</span>
        </InlineNotice>
      ) : null}

      {resultDocumentId && phase === 'success' && ingestionState === 'needs_review' ? (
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
