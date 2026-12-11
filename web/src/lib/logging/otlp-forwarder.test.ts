import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  buildOtlpPayload,
  forwardBffLog,
  isForwardingConfigured,
  resetEnsuredStreamsForTests,
} from '@/lib/logging/otlp-forwarder';
import type { BffLogRecord } from '@/lib/logging/bff-logger';

const RECORD: BffLogRecord = {
  request_id: 'req-1',
  endpoint: '/api/backend/documents',
  status_code: 200,
  latency_ms: 12,
  cache_hit: false,
};

const CONFIG = {
  roleArn: 'arn:aws:iam::1:role/r',
  logGroup: '/aws/finsight/web-prod',
  logStream: 'web-prod-bff',
  region: 'us-east-1',
};

const STS_XML =
  '<AssumeRoleWithWebIdentityResponse><Credentials><AccessKeyId>A</AccessKeyId><SecretAccessKey>S</SecretAccessKey><SessionToken>T</SessionToken><Expiration>2099-01-01T00:00:00Z</Expiration></Credentials></AssumeRoleWithWebIdentityResponse>';

interface FetchOptions {
  otlpStatus?: number;
  createResponse?: () => Response;
}

function installFetch(options: FetchOptions = {}): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const headers = (init?.headers ?? {}) as Record<string, string>;
    if (url.includes('sts.')) {
      return Promise.resolve(new Response(STS_XML, { status: 200 }));
    }
    if (headers['x-amz-target'] === 'Logs_20140328.CreateLogStream') {
      return Promise.resolve(options.createResponse?.() ?? new Response('{}', { status: 200 }));
    }
    if (url.endsWith('/v1/logs')) {
      return Promise.resolve(new Response('{}', { status: options.otlpStatus ?? 200 }));
    }
    return Promise.resolve(new Response('{}', { status: 200 }));
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function callsTo(fetchMock: ReturnType<typeof vi.fn>, target: string): Array<[string, RequestInit?]> {
  return fetchMock.mock.calls.filter(
    ([, init]) => ((init?.headers ?? {}) as Record<string, string>)['x-amz-target'] === target,
  ) as Array<[string, RequestInit?]>;
}

describe('otlp-forwarder', () => {
  beforeEach(() => {
    resetEnsuredStreamsForTests();
    vi.restoreAllMocks();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('isForwardingConfigured requires role and group', () => {
    expect(
      isForwardingConfigured({ webLogRoleArn: null, webLogGroup: '/g', webLogStream: 's', effectiveWebLogRoleArn: null, awsRegion: 'us-east-1' }),
    ).toBe(false);
    expect(
      isForwardingConfigured({ webLogRoleArn: 'arn:aws:iam::1:role/r', webLogGroup: null, webLogStream: 's', effectiveWebLogRoleArn: 'arn:aws:iam::1:role/r', awsRegion: 'us-east-1' }),
    ).toBe(false);
    expect(
      isForwardingConfigured({ webLogRoleArn: 'arn:aws:iam::1:role/r', webLogGroup: '/g', webLogStream: null, effectiveWebLogRoleArn: 'arn:aws:iam::1:role/r', awsRegion: 'us-east-1' }),
    ).toBe(true);
    expect(
      isForwardingConfigured({ webLogRoleArn: 'arn:aws:iam::1:role/r', webLogGroup: '/g', webLogStream: 's', effectiveWebLogRoleArn: 'arn:aws:iam::1:role/r', awsRegion: 'us-east-1' }),
    ).toBe(true);
  });

  it('buildOtlpPayload embeds the record as a JSON string body', () => {
    const payload = buildOtlpPayload([RECORD], '/aws/finsight/web-prod', 'bff') as {
      resourceLogs: Array<{ scopeLogs: Array<{ logRecords: Array<{ body: { stringValue: string } }> }> }>;
    };
    const record = payload.resourceLogs[0]!.scopeLogs[0]!.logRecords[0]!;
    expect(JSON.parse(record.body.stringValue)).toEqual(RECORD);
  });

  it('creates the log stream before the first OTLP post', async () => {
    const fetchMock = installFetch();

    const result = await forwardBffLog(RECORD, CONFIG, 'oidc-token');

    expect(result.ok).toBe(true);
    expect(result.attempts).toBe(1);
    expect(fetchMock).toHaveBeenCalledTimes(3);

    const creates = callsTo(fetchMock, 'Logs_20140328.CreateLogStream');
    expect(creates).toHaveLength(1);
    expect(JSON.parse(creates[0]![1]!.body as string)).toEqual({
      logGroupName: '/aws/finsight/web-prod',
      logStreamName: 'web-prod-bff',
    });
  });

  it('tolerates a stream that already exists', async () => {
    installFetch({
      createResponse: () =>
        new Response('{"__type":"ResourceAlreadyExistsException"}', { status: 400 }),
    });

    const result = await forwardBffLog(RECORD, CONFIG, 'oidc-token');

    expect(result.ok).toBe(true);
  });

  it('only ensures the stream once per process', async () => {
    const fetchMock = installFetch();

    await forwardBffLog(RECORD, CONFIG, 'oidc-token');
    await forwardBffLog(RECORD, CONFIG, 'oidc-token');

    expect(callsTo(fetchMock, 'Logs_20140328.CreateLogStream')).toHaveLength(1);
  });

  it('forwardBffLog returns failure when STS exchange fails', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(new Response('', { status: 403 }));
    vi.stubGlobal('fetch', fetchMock);

    const result = await forwardBffLog(RECORD, CONFIG, 'oidc-token');

    expect(result.ok).toBe(false);
    expect(result.attempts).toBe(0);
    expect(result.error).toContain('403');
  });

  it('forwardBffLog retries bounded times on OTLP failure', async () => {
    const fetchMock = installFetch({ otlpStatus: 500 });

    const result = await forwardBffLog(RECORD, CONFIG, 'oidc-token');

    expect(result.ok).toBe(false);
    expect(result.attempts).toBe(3);

    const otlpCalls = fetchMock.mock.calls.filter(([url]) =>
      String(url).endsWith('/v1/logs'),
    );
    expect(otlpCalls).toHaveLength(3);

    const puts = callsTo(fetchMock, 'Logs_20140328.PutLogEvents');
    expect(puts).toHaveLength(1);
    const markerBody = JSON.parse(puts[0]![1]!.body as string);
    expect(markerBody.logStreamName).toBe('web-prod-bff-delivery-errors');
    expect(JSON.parse(markerBody.logEvents[0].message)).toMatchObject({
      request_id: 'req-1',
      endpoint: 'log-delivery',
    });
  });
});
