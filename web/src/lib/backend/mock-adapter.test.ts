import { describe, expect, it } from 'vitest';

import { mockBackendResponse } from '@/lib/backend/mock-adapter';

async function call(path: string, init?: RequestInit): Promise<Response> {
  return mockBackendResponse(new Request(`http://localhost:3000/api/backend/${path}`, init), path.split('/'));
}

async function body(path: string, init?: RequestInit): Promise<Record<string, unknown>> {
  const response = await call(path, init);
  expect(response.headers.get('cache-control')).toBe('no-store');
  return (await response.json()) as Record<string, unknown>;
}

describe('preview BFF mock adapter', () => {
  it('answers health deterministically', async () => {
    const first = await body('health');
    const second = await body('health');
    expect(first).toEqual(second);
    expect(first).toMatchObject({ status: 'ok', mode: 'mock' });
  });

  it('answers current-user with synthetic identity only', async () => {
    const user = await body('current-user');
    expect(user.company_id).toBe('preview-company-0001');
    expect(user.company_name).toBe('Preview Company');
    expect(JSON.stringify(user)).not.toContain('sahcreatives');
  });

  it('answers the documents list and recycle bin', async () => {
    const list = await body('documents', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ action: 'list' }),
    });
    const recycle = await body('documents', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ action: 'recycle' }),
    });

    const documents = list.documents as Record<string, unknown>[];
    const deleted = recycle.documents as Record<string, unknown>[];
    expect(documents.length).toBeGreaterThan(0);
    expect(documents.every((row) => !row.deleted_at)).toBe(true);
    expect(deleted.every((row) => Boolean(row.deleted_at))).toBe(true);
    expect(JSON.stringify(documents)).toContain('Preview');
  });

  it('answers kpis, charts and dashboard fingerprints', async () => {
    const kpis = await body('kpis');
    expect(kpis.contract_version).toBe(1);
    expect((kpis.items as unknown[]).length).toBeGreaterThan(0);

    const chart = await body('charts/chart-revenue');
    expect(chart.chart_id).toBe('chart-revenue');
    expect((chart.export as Record<string, unknown>).company_name).toBe('Preview Company');

    const fingerprints = await body('dashboard/fingerprints');
    expect(Object.keys(fingerprints.charts as Record<string, string>)).toContain('chart-revenue');
  });

  it('never falls back to an unknown endpoint', async () => {
    const response = await call('unknown/endpoint');
    expect(response.status).toBe(404);
    const payload = (await response.json()) as Record<string, unknown>;
    expect(payload.error).toBe('not_found');
    expect(JSON.stringify(payload)).not.toContain('api.finsight.sahcreatives.com');
  });

  it('contains no production backend URL or real tenant identifier', async () => {
    const responses = await Promise.all([
      body('health'),
      body('current-user'),
      body('kpis'),
      body('charts/chart-revenue'),
      body('dashboard/fingerprints'),
      body('dashboard/layout'),
    ]);
    const serialized = JSON.stringify(responses);
    expect(serialized).not.toContain('api.finsight.sahcreatives.com');
    expect(serialized).not.toContain('aacd404c-30bf-49ec-8675-985b1c308a2e');
  });
});
