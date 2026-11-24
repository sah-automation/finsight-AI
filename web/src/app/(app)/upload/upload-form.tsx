'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';


import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InlineNotice } from '@/components/ui/inline-notice';
import { Input } from '@/components/ui/input';
import { PageHeader } from '@/components/ui/page-header';
import { cn } from '@/lib/cn';
import type { CurrentUser } from '@/lib/auth/current-user';
import { capabilitiesFor, hasPermission } from '@/lib/auth/permissions';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';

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

const PERIOD_RE = /^\d{4}-(?:Q[1-4]|\d{2})$/;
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
    // Allowed types and limits are contract-provided; do not invent defaults.
    return [];
  }, [allowedFileTypes]);

  const maxFileSize = useMemo(() => {
    if (maxFileSizeBytes === null || maxFileSizeBytes === undefined || maxFileSizeBytes === '')
      return Number.POSITIVE_INFINITY;
    const parsed = num(maxFileSizeBytes);
    return parsed ?? Number.POSITIVE_INFINITY;
  }, [maxFileSizeBytes]);

  const documentOptions = useMemo(() => {
    const source = documents ?? initialDocuments ?? [];
    return source.map((record) => ({ id: idOf(record), label: labelOf(record) }));
  }, [documents, initialDocuments]);

  const [uploadType, setUploadType] = useState<string>(allowedTypes[0] ?? 'new');
  const [category, setCategory] = useState<string>('');
  const [period, setPeriod] = useState<string>('');
  const [status, setStatus] = useState<string>('');
  const [replaces, setReplaces] = useState<string>('');
  const [files, setFiles] = useState<File[]>([]);
  const [fileProgress, setFileProgress] = useState<number[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [phase, setPhase] = useState<
    'idle' | 'submitting' | 'duplicate' | 'uploading' | 'checking' | 'success' | 'error'
  >('idle');
  const [progress, setProgress] = useState<number>(0);
  const [duplicateInfo, setDuplicateInfo] = useState<{ documentId?: string; versionId?: string } | null>(
    null,
  );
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
  const [notice, setNotice] = useState<string | null>(null);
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

  const validate = useCallback(() => {
    const next: Record<string, string> = {};
    if (!uploadType || !allowedTypes.includes(uploadType.toLowerCase())) {
      next.uploadType = messages.upload.validationRequired;
    }
    if (!category) {
      next.category = messages.upload.validationRequired;
    } else if (allowedCategories.length > 0 && !allowedCategories.includes(category)) {
      next.category = messages.upload.validationRequired;
    }
    if (!period) {
      next.period = messages.upload.validationRequired;
    } else if (!PERIOD_RE.test(period)) {
      next.period = messages.upload.periodHint;
    }
    if (!status) {
      next.status = messages.upload.validationRequired;
    } else if (!['draft', 'final'].includes(status.toLowerCase())) {
      next.status = messages.upload.validationRequired;
    }
    if (uploadType.toLowerCase() === 'update' && !replaces) {
      next.replaces = messages.upload.validationRequired;
    }
    if (files.length === 0) {
      next.file = messages.upload.validationRequired;
    } else {
      const badFile = files.find((f) => {
        const ext = f.name.split('.').pop()?.toLowerCase() ?? '';
        if (allowedFiles.length > 0 && !allowedFiles.includes(ext)) return true;
        if (f.size > maxFileSize) return true;
        return false;
      });
      if (badFile) {
        const ext = badFile.name.split('.').pop()?.toLowerCase() ?? '';
        next.file =
          allowedFiles.length > 0 && !allowedFiles.includes(ext)
            ? messages.upload.scanRejected
            : messages.upload.error;
      }
    }
    return next;
  }, [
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
  ]);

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
    async (forceBypass: boolean) => {
      const nextErrors = validate();
      setErrors(nextErrors);
      if (Object.keys(nextErrors).length > 0) return;
      if (partitionMissing) return;

      setGeneralError(null);
      setNotice(null);
      setPhase('submitting');
      setProgress(0);
      setFileProgress(files.map(() => 0));

      try {
        let firstDocumentId: string | null = null;

        for (let i = 0; i < files.length; i++) {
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

          // Duplicate check only on the first file: all files share the same
          // category and period, so a duplicate on one is a duplicate on all.
          if (i === 0) {
            const duplicate =
              Boolean(record.duplicate ?? record.is_duplicate ?? record.suggest_update) &&
              uploadType.toLowerCase() === 'new';

            if (duplicate && !forceBypass && !bypassDuplicate) {
              setDuplicateInfo({
                documentId: text(record.suggested_document_id ?? record.document_id),
                versionId: text(record.suggested_version_id),
              });
              setPhase('duplicate');
              return;
            }

            firstDocumentId = text(record.document_id ?? record.documentId ?? record.id) ?? null;
            if (firstDocumentId) setResultDocumentId(firstDocumentId);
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
          const docId =
            i === 0 ? firstDocumentId : text(record.document_id ?? record.documentId ?? record.id);
          if (docId) {
            await pollDocument(docId);
          } else {
            await delay(300);
            setIngestionState('ready');
          }
        }

        setProgress(100);
        setPhase('success');
        setNotice(messages.upload.success);
        if (firstDocumentId && onUploaded) onUploaded(firstDocumentId);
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
    void fetchUpload(true);
  }

  const handleFieldBlur = () => {
    // Revalidate touched fields.
    setErrors(validate());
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
    const added = [...(event.dataTransfer.files ?? [])];
    setFiles((prev) => [...prev, ...added]);
  };

  const handleFileInputChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const added = [...(event.target.files ?? [])];
    setFiles((prev) => [...prev, ...added]);
    event.target.value = '';
  };

  if (partitionMissing) {
    return (
      <div className="space-y-6">
        <PageHeader
          title={messages.navigation.upload}
          description={messages.upload.partitionMissing}
        />
        <div className="max-w-[640px] mx-auto">
          <div
            className="flex items-start gap-3 rounded-md border border-border-subtle bg-warning-subtle p-4 text-sm text-warning"
            role="alert"
          >
            <span>{partitionMsg}</span>
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <a
              href="documents.html"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-border-strong bg-surface px-4 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60 hover:bg-subtle"
            >
              Back to Documents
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
  if (!uploadAllowed) {
    return (
      <div className="space-y-6">
        <PageHeader title={messages.navigation.upload} />
        <EmptyState title={messages.permission.denied} />
      </div>
    );
  }

  return (
    <div className="min-h-0 flex-1">
      <header className="px-6 pb-6 pt-4 border-b border-border-subtle bg-surface">
        <div className="max-w-[640px] mx-auto space-y-2">
          <h1 className="text-xl font-semibold tracking-tight text-primary">{messages.navigation.upload}</h1>
          <p className="text-[12px] leading-[16px] text-muted">{messages.upload.headerSubtitle}</p>
        </div>
      </header>

      <div className="flex-1 overflow-auto px-6 pb-8">
        <div className="max-w-[640px] mx-auto space-y-6">

      {generalError ? (
        <InlineNotice tone="error">
          <span>{generalError}</span>
        </InlineNotice>
      ) : null}

      {notice ? (
        <InlineNotice tone="info">
          <span>{notice}</span>
        </InlineNotice>
      ) : null}

      {duplicateInfo ? (
        <div
          className="flex flex-col gap-3 rounded-md border border-border-subtle bg-warning-subtle p-4"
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
              <>
                This document already exists as version {duplicateInfo.versionId ?? '1'}. Update it instead?
              </>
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
          void fetchUpload(bypassDuplicate);
        }}
        noValidate
        className="max-w-[640px] mx-auto rounded-lg border border-border-subtle bg-surface p-6 flex flex-col gap-5"
      >
        <div className="space-y-2">
          <span className="text-sm font-medium text-primary">{messages.upload.uploadType}</span>
          <div
            role="radiogroup"
            aria-label={messages.upload.uploadType}
            className="grid grid-cols-2 rounded-md bg-subtle p-[3px] gap-[3px] max-w-[280px]"
            aria-labelledby="upload-type-label"
          >
            {allowedTypes.map((type) => (
              <label
                key={type}
                className={cn(
                  'flex items-center justify-center py-[7px] rounded-md cursor-pointer transition-colors duration-150 text-sm font-medium',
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
          <span className="sr-only" id="upload-type-label">
            {messages.upload.uploadType}
          </span>
          {errors.uploadType ? (
            <p className="text-sm text-negative">{errors.uploadType}</p>
          ) : null}
        </div>

        {uploadType.toLowerCase() === 'update' ? (
          <div className="space-y-2">
            <label className="text-sm font-medium text-primary" htmlFor="rep">
              {messages.upload.replaces}
            </label>
            <input
              id="rep"
              list="docs"
              value={replaces}
              onChange={(event) => setReplaces(event.target.value)}
              onBlur={handleFieldBlur}
              className="min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 text-sm text-primary"
              placeholder="Search by name"
              autoComplete="off"
            />
            <datalist id="docs">
              {documentOptions.map((option) => (
                <option key={option.id} value={option.label}>
                  {option.label}
                </option>
              ))}
            </datalist>
            <span className="text-xs text-secondary">
              Choose the document this upload replaces.
            </span>
            {errors.replaces ? (
              <p className="text-sm text-negative">{errors.replaces}</p>
            ) : null}
          </div>
        ) : null}

        <div className="grid grid-cols-2 gap-4">
          <div className="space-y-2">
            <label className="text-sm font-medium text-primary" htmlFor="cat">
              {messages.upload.category}
            </label>
            <select
              id="cat"
              value={category}
              onChange={(event) => setCategory(event.target.value)}
              onBlur={handleFieldBlur}
              className="appearance-auto min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 text-sm text-primary"
              aria-label={messages.upload.category}
            >
              <option value="">{messages.upload.category}</option>
              {allowedCategories.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
            {errors.category ? (
              <p className="text-sm text-negative">{errors.category}</p>
            ) : null}
          </div>
          <div className="space-y-2">
            <label className="text-sm font-medium text-primary" htmlFor="per">
              {messages.upload.period}
            </label>
            <Input
              id="per"
              type="text"
              value={period}
              placeholder={messages.upload.periodHint}
              onChange={(event) => setPeriod(event.target.value)}
              onBlur={handleFieldBlur}
              aria-label={messages.upload.period}
            />
            <span className="text-xs text-secondary">
              Use 2026-Q3 for a quarter or 2026-09 for a month.
            </span>
            {errors.period ? (
              <p className="text-sm text-negative">{errors.period}</p>
            ) : null}
          </div>
        </div>

        <div className="space-y-2">
          <span className="text-sm font-medium text-primary">{messages.upload.status}</span>
          <div
            role="radiogroup"
            aria-label={messages.upload.status}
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
                    'flex items-center justify-center py-[7px] rounded-md cursor-pointer transition-colors duration-150 text-sm font-medium',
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
          <span className="sr-only" id="status-label">
            {messages.upload.status}
          </span>
          {errors.status ? (
            <p className="text-sm text-negative">{errors.status}</p>
          ) : null}
        </div>

        <div className="space-y-2">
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
            aria-label="Choose files to upload"
            className={`flex flex-col items-center gap-2 rounded-md border-[1.5px] border-dashed p-6 text-center cursor-pointer transition-colors duration-150 ${
              dragOver
                ? 'border-border-accent bg-accent-subtle'
                : 'border-border-strong bg-canvas text-secondary'
            }`}
          >
            <svg
              className="size-6 shrink-0"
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
            <div>
              <b className="text-primary font-medium">
              Drag files here
              <span className="text-secondary ml-1"> or choose from your computer</span>
            </b>
            </div>
            <p className="text-xs text-secondary mt-[4px]">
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
            <p className="text-sm text-negative">{errors.file}</p>
          ) : null}
          {files.length > 0 ? (
            <ul className="list-none p-0 flex flex-col gap-2">
              {files.map((f, i) => {
                const sizeMB = (f.size / 1048576).toFixed(1) + ' MB';
                const p = fileProgress[i] ?? 0;
                return (
                  <li
                    key={`${f.name}-${i}-${f.size}`}
                    className="grid grid-cols-[auto_minmax(0,1fr)_auto] gap-3 items-center rounded-md border border-border-subtle bg-surface p-3"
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
                      <div className="text-xs text-secondary">{sizeMB}</div>
                      {p > 0 && p < 100 ? (
                        <div
                          className="h-[4px] w-full overflow-hidden rounded-[2px] bg-subtle mt-6"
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
                      onClick={() =>
                        setFiles((prev) => prev.filter((_, idx) => idx !== i))
                      }
                      aria-label={`Remove ${f.name}`}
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
            href="documents.html"
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-border-strong bg-surface px-4 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60 hover:bg-subtle"
          >
            Cancel
          </a>
          <Button
            type="submit"
            variant="primary"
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
            className="flex items-start gap-3 rounded-md p-3 border border-border-subtle bg-info-subtle text-sm text-info"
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
            <span>
              {messages.upload.success}
              {resultDocumentId ? ` (${resultDocumentId})` : ''}
            </span>
          </div>
          <div className="flex justify-end gap-2">
            <a
              href="documents.html"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-border-inverse bg-inverse text-inverse-text px-4 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus hover:opacity-90"
            >
              View in Documents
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
