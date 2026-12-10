import 'server-only';

import { DeleteCommand, DynamoDBDocumentClient, GetCommand, PutCommand } from '@aws-sdk/lib-dynamodb';
import { describe, expect, it, vi } from 'vitest';

import { DynamoSessionStore } from '@/lib/auth/dynamo-session-store';
import type { SessionRecord } from '@/lib/auth/session-store';

const RECORD: SessionRecord = {
  id: 'opaque-session-id',
  username: 'user@example.com',
  companyId: 'company-1',
  role: 'company_admin',
  userId: 'user-1',
  accessToken: 'access',
  idToken: 'id',
  refreshToken: 'refresh',
  accessTokenExpiresAt: 1_700_000_000_000,
  createdAt: 1_700_000_000_000,
  expiresAt: 1_700_600_000_000,
};

function credentialsMatching(accessKeyId: string) {
  return {
    accessKeyId,
    secretAccessKey: 'secret', // pragma: allowlist secret
    sessionToken: 'token',
    expiration: new Date(Date.now() + 900_000),
  };
}

class StubDocumentClient {
  readonly sent: unknown[] = [];
  constructor(private readonly responses: unknown[] = []) {}
  async send(command: unknown): Promise<unknown> {
    this.sent.push(command);
    return this.responses.shift() ?? {};
  }
}

function commandInput(command: unknown): Record<string, unknown> {
  return (command as { input: Record<string, unknown> }).input;
}

describe('DynamoSessionStore', () => {
  it('keys reads and deletes by session_id alone', async () => {
    const client = new StubDocumentClient([{ Item: undefined }, {}]);
    const store = new DynamoSessionStore({
      tableName: 'finsight-sessions',
      region: 'us-east-1',
      client: client as unknown as DynamoDBDocumentClient,
    });

    await store.get(RECORD.id);
    await store.delete(RECORD.id);

    const [get, del] = client.sent;
    expect(get).toBeInstanceOf(GetCommand);
    expect(del).toBeInstanceOf(DeleteCommand);
    expect(commandInput(get).Key).toEqual({ session_id: RECORD.id });
    expect(commandInput(del).Key).toEqual({ session_id: RECORD.id });
    expect(commandInput(get).TableName).toBe('finsight-sessions');
  });

  it('writes the session with session_id as the partition attribute', async () => {
    const client = new StubDocumentClient();
    const store = new DynamoSessionStore({
      tableName: 'finsight-sessions',
      region: 'us-east-1',
      client: client as unknown as DynamoDBDocumentClient,
    });

    await store.set(RECORD);

    const [put] = client.sent;
    expect(put).toBeInstanceOf(PutCommand);
    expect(commandInput(put).Item).toMatchObject({ session_id: RECORD.id });
  });

  it('resolves request credentials for every operation it signs', async () => {
    const resolveCredentials = vi.fn(async () => credentialsMatching('AKIA-1'));
    const client = new StubDocumentClient([{ Item: undefined }, {}, {}]);
    const store = new DynamoSessionStore({
      tableName: 'finsight-sessions',
      region: 'us-east-1',
      credentials: resolveCredentials,
      clientFactory: () => client as unknown as DynamoDBDocumentClient,
    });

    await store.get(RECORD.id);
    await store.set(RECORD);
    await store.delete(RECORD.id);

    // Credentials are short-lived, so they are resolved per operation rather
    // than captured once when the store is constructed.
    expect(resolveCredentials).toHaveBeenCalledTimes(3);
  });

  it('rebuilds the client when the assumed credentials rotate', async () => {
    const keys = ['AKIA-1', 'AKIA-1', 'AKIA-2'];
    const resolveCredentials = vi.fn(async () => credentialsMatching(keys.shift() ?? 'AKIA-2'));
    const client = new StubDocumentClient([{ Item: undefined }, { Item: undefined }, {}]);
    const clientFactory = vi.fn(() => client as unknown as DynamoDBDocumentClient);
    const store = new DynamoSessionStore({
      tableName: 'finsight-sessions',
      region: 'us-east-1',
      credentials: resolveCredentials,
      clientFactory,
    });

    await store.get(RECORD.id);
    await store.get(RECORD.id);
    await store.get(RECORD.id);

    // One client per assumed key, not one per call.
    expect(clientFactory).toHaveBeenCalledTimes(2);
  });

  it('fails loudly when no credential source is configured', async () => {
    const store = new DynamoSessionStore({
      tableName: 'finsight-sessions',
      region: 'us-east-1',
    });

    await expect(store.get(RECORD.id)).rejects.toThrow(/credential/i);
  });
});
