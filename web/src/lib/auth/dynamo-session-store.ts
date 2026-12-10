import 'server-only';

import { DeleteCommand, DynamoDBDocumentClient, GetCommand, PutCommand } from '@aws-sdk/lib-dynamodb';
import { DynamoDBClient } from '@aws-sdk/client-dynamodb';

import type { CredentialResolver } from '@/lib/aws/vercel-identity';
import type { StsCredentials } from '@/lib/aws/sts';
import type { SessionRecord, SessionStore } from '@/lib/auth/session-store';

interface DynamoSessionStoreOptions {
  tableName: string;
  region: string;
  /**
   * Resolves short-lived request credentials (Vercel OIDC -> STS). Required in
   * production: the BFF deliberately has no long-lived AWS keys.
   */
  credentials?: CredentialResolver;
  client?: DynamoDBDocumentClient;
  clientFactory?: (credentials: StsCredentials) => DynamoDBDocumentClient;
}

function toItem(record: SessionRecord): Record<string, unknown> {
  return {
    session_id: record.id,
    username: record.username,
    company_id: record.companyId,
    role: record.role,
    user_id: record.userId,
    access_token: record.accessToken,
    id_token: record.idToken,
    refresh_token: record.refreshToken,
    access_token_expires_at: record.accessTokenExpiresAt,
    created_at: record.createdAt,
    expires_at: Math.floor(record.expiresAt / 1000),
  };
}

function toRecord(item: Record<string, unknown>): SessionRecord | null {
  const id = item.session_id;
  const username = item.username;
  const companyId = item.company_id;
  const role = item.role;
  const userId = item.user_id;
  const accessToken = item.access_token;
  const idToken = item.id_token;
  const refreshToken = item.refresh_token;
  const accessTokenExpiresAt = item.access_token_expires_at;
  const createdAt = item.created_at;
  const expiresAt = item.expires_at;
  if (
    typeof id !== 'string' ||
    typeof username !== 'string' ||
    typeof accessToken !== 'string' ||
    typeof idToken !== 'string' ||
    typeof refreshToken !== 'string' ||
    typeof accessTokenExpiresAt !== 'number' ||
    typeof createdAt !== 'number' ||
    typeof expiresAt !== 'number'
  ) {
    return null;
  }
  return {
    id,
    username,
    companyId: typeof companyId === 'string' ? companyId : undefined,
    role: typeof role === 'string' ? role : undefined,
    userId: typeof userId === 'string' ? userId : undefined,
    accessToken,
    idToken,
    refreshToken,
    accessTokenExpiresAt,
    createdAt,
    expiresAt: expiresAt * 1000,
  };
}

/**
 * Server-side session store backed by the shared DynamoDB table. Only the
 * opaque session id travels to the browser.
 *
 * Rows are keyed by ``session_id`` alone because that is all the session cookie
 * carries. Credentials are resolved for every operation (STS responses live for
 * minutes) and a document client is reused until the assumed key rotates.
 */
export class DynamoSessionStore implements SessionStore {
  private readonly tableName: string;
  private readonly region: string;
  private readonly credentials?: CredentialResolver;
  private readonly clientFactory: (credentials: StsCredentials) => DynamoDBDocumentClient;
  private readonly fixedClient?: DynamoDBDocumentClient;
  private client: DynamoDBDocumentClient | null = null;
  private clientAccessKeyId: string | null = null;

  constructor(options: DynamoSessionStoreOptions) {
    this.tableName = options.tableName;
    this.region = options.region;
    this.credentials = options.credentials;
    this.fixedClient = options.client;
    this.clientFactory =
      options.clientFactory ??
      ((credentials) =>
        DynamoDBDocumentClient.from(
          new DynamoDBClient({ region: options.region, credentials }),
          { marshallOptions: { removeUndefinedValues: true } },
        ));
  }

  private async resolveClient(): Promise<DynamoDBDocumentClient> {
    if (this.fixedClient) {
      return this.fixedClient;
    }
    if (!this.credentials) {
      throw new Error(
        'DynamoSessionStore requires a credential source in production; refusing to use ambient AWS credentials',
      );
    }
    const credentials = await this.credentials();
    if (!this.client || this.clientAccessKeyId !== credentials.accessKeyId) {
      this.client = this.clientFactory(credentials);
      this.clientAccessKeyId = credentials.accessKeyId;
    }
    return this.client;
  }

  async get(id: string): Promise<SessionRecord | null> {
    const client = await this.resolveClient();
    const response = await client.send(
      new GetCommand({
        TableName: this.tableName,
        Key: { session_id: id },
        ConsistentRead: true,
      }),
    );
    if (!response.Item) {
      return null;
    }
    return toRecord(response.Item);
  }

  async set(record: SessionRecord): Promise<void> {
    const client = await this.resolveClient();
    await client.send(
      new PutCommand({
        TableName: this.tableName,
        Item: toItem(record),
      }),
    );
  }

  async delete(id: string): Promise<void> {
    const client = await this.resolveClient();
    await client.send(
      new DeleteCommand({
        TableName: this.tableName,
        Key: { session_id: id },
      }),
    );
  }
}
