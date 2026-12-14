'use client';

import { useCallback, useState } from 'react';

import { messages } from '@/lib/messages';
import { resolveDocumentId } from '@/lib/upload/validation';

/** Shape of the form values the submission needs. */
export interface UploadSubmissionValues {
  uploadType: string;
  allowedTypes: readonly string[];
  category: string;
  allowedCategories: readonly string[];
  period: string;
  status: string;
  replaces: string;
  files: readonly File[];
  limits: { allowedExtensions: readonly string[]; maxFileSizeBytes: number };
  bypassDuplicate: boolean;
  userCompanyId: string | undefined;
}

/** Response shape returned by the injected `postUpload` client. */
export interface UploadResponse {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
  text: () => Promise<string>;
}

export interface UseUploadSubmissionArgs {
  /** Pure field validation; called by submit before any network request. */
  validate: (values: UploadSubmissionValues) => Record<string, string>;
  /** Reported when validation fails; the form owns the errors state. */
  onValidationError: (errors: Record<string, string>) => void;
  postUpload: (body: Record<string, unknown>) => Promise<UploadResponse>;
  directUpload: (
    file: File,
    url: string,
    onProgress: (value: number) => void,
    headers?: Record<string, string>,
  ) => Promise<void>;
  pollDocument: (documentId: string) => Promise<{ state: string | null; reason: string | null } | null>;
  onUploaded?: (documentId: string) => void;
  partitionMessage: string;
}

export type SubmissionPhase =
  | 'idle'
  | 'submitting'
  | 'duplicate'
  | 'uploading'
  | 'checking'
  | 'success'
  | 'error';

export interface SubmissionDuplicateInfo {
  documentId?: string;
  versionId?: string;
  fileName?: string;
  category?: string;
  period?: string;
}

export interface SubmissionState {
  phase: SubmissionPhase;
  progress: number;
  fileProgress: number[];
  duplicateInfo: SubmissionDuplicateInfo | null;
  resumeFrom: number;
  resultDocumentId: string | null;
  generalError: string | null;
  ingestionState: string | null;
  ingestionReason: string | null;
  partitionMissing: boolean;
  partitionMsg: string;
  bypassDuplicate: boolean;
}

export interface SubmissionActions {
  submit: (forceBypass: boolean, from: number, values: UploadSubmissionValues) => Promise<void>;
  uploadAnyway: () => void;
  reset: () => void;
}

export function useUploadSubmission(args: UseUploadSubmissionArgs): {
  state: SubmissionState;
  actions: SubmissionActions;
} {
  const {
    validate,
    onValidationError,
    postUpload,
    directUpload,
    pollDocument,
    onUploaded,
    partitionMessage,
  } = args;

  const [phase, setPhase] = useState<SubmissionPhase>('idle');
  const [progress, setProgress] = useState(0);
  const [fileProgress, setFileProgress] = useState<number[]>([]);
  const [duplicateInfo, setDuplicateInfo] = useState<SubmissionDuplicateInfo | null>(null);
  const [resumeFrom, setResumeFrom] = useState(0);
  const [resultDocumentId, setResultDocumentId] = useState<string | null>(null);
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [ingestionState, setIngestionState] = useState<string | null>(null);
  const [ingestionReason, setIngestionReason] = useState<string | null>(null);
  const [partitionMissing, setPartitionMissing] = useState(false);
  const [partitionMsg, setPartitionMsg] = useState(partitionMessage);
  const [bypassDuplicate, setBypassDuplicate] = useState(false);

  const reset = useCallback(() => {
    setPhase('idle');
    setProgress(0);
    setFileProgress([]);
    setDuplicateInfo(null);
    setResumeFrom(0);
    setResultDocumentId(null);
    setGeneralError(null);
    setIngestionState(null);
    setIngestionReason(null);
    setPartitionMissing(false);
    setPartitionMsg(partitionMessage);
    setBypassDuplicate(false);
  }, [partitionMessage]);

  const uploadAnyway = useCallback(() => {
    setBypassDuplicate(true);
    setDuplicateInfo(null);
    setPhase('idle');
  }, []);

  const submit = useCallback(
    async (forceBypass: boolean, from: number, values: UploadSubmissionValues) => {
      const nextErrors = validate(values);
      if (Object.keys(nextErrors).length > 0) {
        onValidationError(nextErrors);
        return;
      }
      if (partitionMissing) return;

      setGeneralError(null);
      setPhase('submitting');
      setProgress((from / Math.max(1, values.files.length)) * 100);
      setFileProgress(values.files.map((_, idx) => (idx < from ? 100 : 0)));

      try {
        let firstDocumentId: string | null = null;

        for (let i = from; i < values.files.length; i++) {
          const f = values.files[i];
          if (!f) continue;

          const body: Record<string, unknown> = {
            company_id: values.userCompanyId,
            document_category: values.category,
            period: values.period,
            status: values.status.toLowerCase(),
            upload_type: values.uploadType.toLowerCase(),
            file: f.name,
            content_type: f.type,
          };
          if (values.uploadType.toLowerCase() === 'update' && values.replaces) {
            body.replaces_document_id = values.replaces;
          }
          if (forceBypass || bypassDuplicate) {
            body.skip_duplicate = true;
            body.force_new = true;
          }

          const response = await postUpload(body);

          if (!response.ok) {
            const parsed = (await response.json().catch(() => null)) as
              | Record<string, unknown>
              | null;
            const isPartition =
              response.status === 409 ||
            Boolean(parsed && /partition/i.test(String(parsed?.detail ?? parsed?.message ?? '')));
            if (isPartition) {
              setPartitionMissing(true);
              setPartitionMsg(
                String(parsed?.detail ?? parsed?.message ?? partitionMessage),
              );
              setPhase('idle');
              return;
            }
            throw new Error('upload_failed');
          }

          const payload = (await response.json()) as Record<string, unknown>;
          const record = payload ?? {};

          if (record.partition_missing === true || record.partitionMissing === true) {
            setPartitionMissing(true);
            setPartitionMsg(
              String(
                record.detail ?? record.message ?? record.partition_message ?? partitionMessage,
              ),
            );
            setPhase('idle');
            return;
          }

          const duplicate =
            Boolean(
              record.duplicate ?? record.is_duplicate ?? record.suggest_update,
            ) && values.uploadType.toLowerCase() === 'new';

          if (duplicate && !forceBypass && !bypassDuplicate) {
            setDuplicateInfo({
              documentId: text(record.suggested_document_id ?? record.document_id),
              versionId: text(record.suggested_version_id),
              fileName: f.name,
              category: values.category,
              period: values.period,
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

          const uploadUrl = resolveUploadUrl(record);

          setPhase('uploading');
          setFileProgress((prev) => {
            const next = [...prev];
            next[i] = 10;
            return next;
          });
          const uploadHeaders = resolveUploadHeaders(record);
          if (f && uploadUrl) {
            await directUpload(f, uploadUrl, (value) => {
              setFileProgress((prev) => {
                const next = [...prev];
                next[i] = value;
                return next;
              });
              setProgress(((i + value / 100) / values.files.length) * 100);
            }, uploadHeaders);
          }
          setFileProgress((prev) => {
            const next = [...prev];
            next[i] = 100;
            return next;
          });

          setPhase('checking');
          setIngestionState('processing');
          const docId = i === from ? firstDocumentId : documentId;
          if (docId) {
            const polled = await pollDocument(docId);
            if (polled) {
              setIngestionState(polled.state ?? 'ready');
              setIngestionReason(polled.reason ?? null);
            } else {
              await new Promise((resolve) => setTimeout(resolve, 300));
              setIngestionState('ready');
            }
          } else {
            await new Promise((resolve) => setTimeout(resolve, 300));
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
      validate,
      onValidationError,
      postUpload,
      directUpload,
      pollDocument,
      onUploaded,
      partitionMissing,
      bypassDuplicate,
      partitionMessage,
      resultDocumentId,
    ],
  );

  return {
    state: {
      phase,
      progress,
      fileProgress,
      duplicateInfo,
      resumeFrom,
      resultDocumentId,
      generalError,
      ingestionState,
      ingestionReason,
      partitionMissing,
      partitionMsg,
      bypassDuplicate,
    },
    actions: { submit, uploadAnyway, reset },
  };
}

function text(value: unknown): string | undefined {
  if (value === null || value === undefined) return undefined;
  const result = String(value).trim();
  return result || undefined;
}

/** Resolve the upload URL from any of the backend response shapes. */
function resolveUploadUrl(record: Record<string, unknown>): string | undefined {
  const direct =
    text(record.upload_url ?? record.presigned_url ?? record.url ?? record.link);
  if (direct) return direct;
  const objectField =
    record.upload_url && typeof record.upload_url === 'object'
      ? (record.upload_url as Record<string, unknown>)
      : record.presigned_url && typeof record.presigned_url === 'object'
        ? (record.presigned_url as Record<string, unknown>)
        : null;
  return text(objectField?.url ?? objectField?.href ?? objectField?.upload_url);
}

/** Resolve signed headers for direct-to-storage upload (S3 presign may sign headers). */
function resolveUploadHeaders(record: Record<string, unknown>): Record<string, string> | undefined {
  const raw =
    (record.headers && typeof record.headers === 'object' ? (record.headers as Record<string, unknown>) : null) ??
    (record.upload_headers && typeof record.upload_headers === 'object' ? (record.upload_headers as Record<string, unknown>) : null) ??
    (record.required_headers && typeof record.required_headers === 'object' ? (record.required_headers as Record<string, unknown>) : null) ??
    (record.presigned_upload && typeof record.presigned_upload === 'object'
      ? ((record.presigned_upload as Record<string, unknown>).headers as Record<string, unknown> | undefined)
      : undefined);
  if (!raw || typeof raw !== 'object') return undefined;
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(raw)) {
    if (v === null || v === undefined) continue;
    const key = String(k).trim();
    const val = String(v);
    if (!key) continue;
    out[key] = val;
  }
  return Object.keys(out).length > 0 ? out : undefined;
}
