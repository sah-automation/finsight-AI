import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { buildOtlpPayload, forwardBffLog, isForwardingConfigured } from '@/lib/logging/otlp-forwarder';
import type { BffLogRecord } from '@/lib/logging/bff-logger';

const RECORD: BffLogRecord = {
  request_id: 'req-1',
  endpoint: '/api/backend/documents',
  status_code: 200,
  latency_ms: 12,
  cache_hit: false,
};

describe('otlp-forwarder', () => {
  beforeEach(() => {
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

  it('forwardBffLog succeeds when STS and OTLP both succeed', async () => {
    const fetchMock = vi.fn();
    fetchMock.mockResolvedValueOnce(
      new Response(
        '<AssumeRoleWithWebIdentityResponse><Credentials><AccessKeyId>A</AccessKeyId><SecretAccessKey>S</SecretAccessKey><SessionToken>T</SessionToken><Expiration>2099-01-01T00:00:00Z</Expiration></Credentials></AssumeRoleWithWebIdentityResponse>',
        { status: 200 },
      ),
    );
    fetchMock.mockResolvedValueOnce(new Response('', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);

    const result = await forwardBffLog(RECORD, {
      roleArn: 'arn:aws:iam::1:role/r',
      logGroup: '/aws/finsight/web-prod',
      logStream: 'bff',
      region: 'us-east-1',
    }, 'oidc-token');

    expect(result.ok).toBe(true);
    expect(result.attempts).toBe(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('forwardBffLog returns failure when STS exchange fails', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(new Response('', { status: 403 }));
    vi.stubGlobal('fetch', fetchMock);

    const result = await forwardBffLog(RECORD, {
      roleArn: 'arn:aws:iam::1:role/r',
      logGroup: '/aws/finsight/web-prod',
      logStream: 'bff',
      region: 'us-east-1',
    }, 'oidc-token');

    expect(result.ok).toBe(false);
    expect(result.attempts).toBe(0);
    expect(result.error).toContain('403');
  });

  it('forwardBffLog retries bounded times on OTLP failure', async () => {
    const fetchMock = vi.fn();
    fetchMock.mockResolvedValueOnce(
      new Response(
        '<AssumeRoleWithWebIdentityResponse><Credentials><AccessKeyId>A</AccessKeyId><SecretAccessKey>S</SecretAccessKey><SessionToken>T</SessionToken><Expiration>2099-01-01T00:00:00Z</Expiration></Credentials></AssumeRoleWithWebIdentityResponse>',
        { status: 200 },
      ),
    );
    fetchMock.mockResolvedValue(new Response('', { status: 500 }));
    vi.stubGlobal('fetch', fetchMock);

    const result = await forwardBffLog(RECORD, {
      roleArn: 'arn:aws:iam::1:role/r',
      logGroup: '/aws/finsight/web-prod',
      logStream: 'bff',
      region: 'us-east-1',
    }, 'oidc-token');

    expect(result.ok).toBe(false);
    expect(result.attempts).toBe(3);
    expect(fetchMock).toHaveBeenCalledTimes(6);
  });
});
