import 'server-only';

import { SignatureV4 } from '@smithy/signature-v4';
import { Sha256 } from '@smithy/core/checksum';

import { assumeRoleWithWebIdentity, type StsCredentials } from '@/lib/aws/sts';

import type { BffLogRecord } from './bff-logger';

const OTLP_PATH = '/v1/logs';
const MAX_ATTEMPTS = 3;
const BASE_BACKOFF_MS = 200;

/**
 * Streams this process has already ensured. The OTLP endpoint refuses a POST
 * whose log stream does not exist yet (it does not auto-create one), so the
 * stream is created explicitly before the first delivery in each instance.
 */
const ensuredStreams = new Set<string>();

export function resetEnsuredStreamsForTests(): void {
  ensuredStreams.clear();
}

export interface OtlpForwardingConfig {
  roleArn: string;
  logGroup: string;
  logStream: string;
  region: string;
}

export type OtlpCredentials = StsCredentials;

export interface ForwardResult {
  ok: boolean;
  attempts: number;
  statusCode?: number;
  error?: string;
}

export function isForwardingConfigured(config: {
  webLogRoleArn: string | null;
  webLogGroup: string | null;
  webLogStream: string | null;
  effectiveWebLogRoleArn: string | null;
  awsRegion: string;
}): config is { webLogRoleArn: string | null; webLogGroup: string; webLogStream: string; effectiveWebLogRoleArn: string; awsRegion: string } {
  return Boolean(config.effectiveWebLogRoleArn && config.webLogGroup);
}

/** Build the OTLP/HTTP JSON body from one or more allow-listed records. */
export function buildOtlpPayload(records: BffLogRecord[], logGroup: string, logStream: string): unknown {
  const now = Date.now() * 1_000_000; // nanoseconds
  return {
    resourceLogs: [
      {
        resource: {
          attributes: [
            { key: 'service.name', value: { stringValue: 'finsight-web-bff' } },
            { key: 'aws.log.group', value: { stringValue: logGroup } },
            { key: 'aws.log.stream', value: { stringValue: logStream } },
          ],
        },
        scopeLogs: [
          {
            scope: { name: 'finsight-web-bff' },
            logRecords: records.map((record) => ({
              timeUnixNano: String(now),
              severityNumber: 9,
              severityText: 'INFO',
              body: { stringValue: JSON.stringify(record) },
              attributes: [],
            })),
          },
        ],
      },
    ],
  };
}

/** SigV4-sign and POST an OTLP payload to the CloudWatch Logs OTLP endpoint. */
export async function postOtlp(
  region: string,
  logGroup: string,
  logStream: string,
  payload: unknown,
  creds: OtlpCredentials,
): Promise<{ ok: boolean; status: number }> {
  const host = `logs.${region}.amazonaws.com`;
  const body = JSON.stringify(payload);
  const signer = new SignatureV4({
    service: 'logs',
    region,
    credentials: {
      accessKeyId: creds.accessKeyId,
      secretAccessKey: creds.secretAccessKey,
      sessionToken: creds.sessionToken,
    },
    sha256: Sha256,
  });

  const request = {
    method: 'POST',
    hostname: host,
    path: OTLP_PATH,
    protocol: 'https:',
    headers: {
      host,
      'content-type': 'application/json',
      'x-aws-log-group': logGroup,
      'x-aws-log-stream': logStream,
    },
    body,
  };

  const signed = await signer.sign(request);
  const url = `https://${host}${OTLP_PATH}`;
  const response = await fetch(url, {
    method: 'POST',
    headers: signed.headers as Record<string, string>,
    body,
  });
  return { ok: response.ok, status: response.status };
}

/** Create a log stream, tolerating the already-exists response. */
async function createLogStream(
  region: string,
  logGroup: string,
  logStream: string,
  creds: OtlpCredentials,
): Promise<void> {
  const host = `logs.${region}.amazonaws.com`;
  const signer = new SignatureV4({
    service: 'logs',
    region,
    credentials: {
      accessKeyId: creds.accessKeyId,
      secretAccessKey: creds.secretAccessKey,
      sessionToken: creds.sessionToken,
    },
    sha256: Sha256,
  });
  const body = JSON.stringify({ logGroupName: logGroup, logStreamName: logStream });
  const req = {
    method: 'POST',
    hostname: host,
    path: '/',
    protocol: 'https:',
    headers: {
      host,
      'content-type': 'application/x-amz-json-1.1',
      'x-amz-target': 'Logs_20140328.CreateLogStream',
    },
    body,
  };
  const signed = await signer.sign(req);
  const response = await fetch(`https://${host}/`, {
    method: 'POST',
    headers: signed.headers as Record<string, string>,
    body,
  });
  if (response.ok) {
    return;
  }
  const text = await response.text().catch(() => '');
  if (response.status === 400 && text.includes('ResourceAlreadyExists')) {
    return;
  }
  throw new Error(`CreateLogStream failed: ${response.status}`);
}

/** Ensure the OTLP target stream exists once per process. */
async function ensureLogStream(
  config: OtlpForwardingConfig,
  creds: OtlpCredentials,
): Promise<void> {
  const key = `${config.region}|${config.logGroup}|${config.logStream}`;
  if (ensuredStreams.has(key)) {
    return;
  }
  await createLogStream(config.region, config.logGroup, config.logStream, creds);
  ensuredStreams.add(key);
}

/** Write a delivery-failure marker via the CloudWatch Logs API (best effort). */
async function writeFailureMarker(
  config: OtlpForwardingConfig,
  creds: OtlpCredentials,
  requestId: string,
): Promise<void> {
  const host = `logs.${config.region}.amazonaws.com`;
  // CloudWatch log stream names may not contain `/` or `:`.
  const streamName = `${config.logStream.replace(/[/:]/g, '-')}-delivery-errors`;
  const marker = {
    request_id: requestId,
    endpoint: 'log-delivery',
    status_code: 503,
    latency_ms: 0,
    cache_hit: false,
  };
  const body = JSON.stringify({
    logGroupName: config.logGroup,
    logStreamName: streamName,
    logEvents: [{ timestamp: Date.now(), message: JSON.stringify(marker) }],
  });

  await createLogStream(config.region, config.logGroup, streamName, creds);

  const signer = new SignatureV4({
    service: 'logs',
    region: config.region,
    credentials: {
      accessKeyId: creds.accessKeyId,
      secretAccessKey: creds.secretAccessKey,
      sessionToken: creds.sessionToken,
    },
    sha256: Sha256,
  });
  const req = {
    method: 'POST',
    hostname: host,
    path: '/',
    protocol: 'https:',
    headers: {
      host,
      'content-type': 'application/x-amz-json-1.1',
      'x-amz-target': 'Logs_20140328.PutLogEvents',
    },
    body,
  };
  const signed = await signer.sign(req);
  await fetch(`https://${host}/`, {
    method: 'POST',
    headers: signed.headers as Record<string, string>,
    body,
  });
}

/** Deliver a single record (or batch) with bounded retries; never throws. */
export async function forwardBffLog(
  record: BffLogRecord,
  config: OtlpForwardingConfig,
  oidcToken: string,
): Promise<ForwardResult> {
  let creds: OtlpCredentials;
  try {
    creds = await assumeRoleWithWebIdentity(oidcToken, config.roleArn, config.region);
  } catch (error) {
    return { ok: false, attempts: 0, error: error instanceof Error ? error.message : String(error) };
  }

  // The OTLP endpoint rejects a POST for a stream that does not exist yet.
  // Failure here is not fatal: the POST below surfaces the authoritative error.
  try {
    await ensureLogStream(config, creds);
  } catch {
    // ignore - the OTLP attempt reports delivery status
  }

  const payload = buildOtlpPayload([record], config.logGroup, config.logStream);

  let lastStatus: number | undefined;
  let lastError: string | undefined;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt += 1) {
    try {
      const result = await postOtlp(config.region, config.logGroup, config.logStream, payload, creds);
      lastStatus = result.status;
      if (result.ok) {
        return { ok: true, attempts: attempt, statusCode: result.status };
      }
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
    }
    if (attempt < MAX_ATTEMPTS) {
      await new Promise((resolve) => setTimeout(resolve, BASE_BACKOFF_MS * attempt));
    }
  }
  // Best-effort failure marker for the CloudWatch alarm (issue #396): written
  // via the CloudWatch Logs API (a separate transport from the OTLP endpoint)
  // so it can land even when the OTLP POST itself is what failed.
  try {
    await writeFailureMarker(config, creds, record.request_id);
  } catch {
    // ignore - best effort
  }
  return { ok: false, attempts: MAX_ATTEMPTS, statusCode: lastStatus, error: lastError };
}
