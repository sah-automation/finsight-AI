import { SignatureV4 } from '@smithy/signature-v4';
import { Sha256 } from '@smithy/core/checksum';

import 'server-only';

import type { BffLogRecord } from './bff-logger';

const OTLP_PATH = '/v1/logs';
const MAX_ATTEMPTS = 3;
const BASE_BACKOFF_MS = 200;

export interface OtlpForwardingConfig {
  roleArn: string;
  logGroup: string;
  logStream: string;
  region: string;
}

export interface OtlpCredentials {
  accessKeyId: string;
  secretAccessKey: string;
  sessionToken: string;
  expiration: Date;
}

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
  awsRegion: string;
}): config is { webLogRoleArn: string; webLogGroup: string; webLogStream: string; awsRegion: string } {
  return Boolean(config.webLogRoleArn && config.webLogGroup && config.webLogStream);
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

/** Exchange a Vercel OIDC token for temporary AWS credentials via STS. */
export async function assumeRoleWithWebIdentity(
  token: string,
  roleArn: string,
  region: string,
): Promise<OtlpCredentials> {
  const endpoint = `https://sts.${region}.amazonaws.com/`;
  const body = new URLSearchParams({
    Action: 'AssumeRoleWithWebIdentity',
    Version: '2011-06-15',
    RoleArn: roleArn,
    RoleSessionName: 'finsight-web-bff',
    WebIdentityToken: token,
    DurationSeconds: '900',
  }).toString();

  const response = await fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  });
  if (!response.ok) {
    throw new Error(`STS AssumeRoleWithWebIdentity failed: ${response.status}`);
  }
  const xml = await response.text();
  const get = (tag: string): string => {
    const m = xml.match(new RegExp(`<${tag}>([^<]+)</${tag}>`));
    if (!m || !m[1]) throw new Error(`Missing ${tag} in STS response`);
    return m[1];
  };
  return {
    accessKeyId: get('AccessKeyId'),
    secretAccessKey: get('SecretAccessKey'),
    sessionToken: get('SessionToken'),
    expiration: new Date(get('Expiration')),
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
      'x-aws-logs-group': logGroup,
      'x-aws-logs-stream': logStream,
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
  return { ok: false, attempts: MAX_ATTEMPTS, statusCode: lastStatus, error: lastError };
}
