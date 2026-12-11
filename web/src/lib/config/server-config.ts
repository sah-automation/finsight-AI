import 'server-only';

export type SessionStoreKind = 'memory' | 'dynamodb';
export type ApiTarget = 'backend' | 'mock';

export interface ServerConfig {
  nodeEnv: string;
  apiTarget: ApiTarget;
  backendApiUrl: string;
  backendRequestTimeoutMs: number;
  cognitoRegion: string;
  cognitoUserPoolId: string;
  cognitoClientId: string;
  sessionStore: SessionStoreKind;
  sessionTableName: string | null;
  sessionRoleArn: string | null;
  sessionCookieName: string;
  sessionCookieSecure: boolean;
  sessionTtlSeconds: number;
  sessionRefreshAheadSeconds: number;
  awsRegion: string;
  webLogRoleArn: string | null;
  webLogGroup: string | null;
  webLogStream: string | null;
  effectiveWebLogRoleArn: string | null;
}

export class ServerConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'ServerConfigError';
  }
}

function required(env: NodeJS.ProcessEnv, name: string): string {
  const value = env[name]?.trim();
  if (!value) {
    throw new ServerConfigError(`Missing required server configuration: ${name}`);
  }
  return value;
}

function integer(
  env: NodeJS.ProcessEnv,
  name: string,
  fallback: number,
  min: number,
  max: number,
): number {
  const raw = env[name]?.trim();
  if (!raw) {
    return fallback;
  }
  if (!/^\d+$/.test(raw)) {
    throw new ServerConfigError(`${name} must be a whole number`);
  }
  const value = Number(raw);
  if (value < min || value > max) {
    throw new ServerConfigError(`${name} must be between ${min} and ${max}`);
  }
  return value;
}

function boolean(env: NodeJS.ProcessEnv, name: string, fallback: boolean): boolean {
  const raw = env[name]?.trim().toLowerCase();
  if (!raw) {
    return fallback;
  }
  if (raw === 'true') {
    return true;
  }
  if (raw === 'false') {
    return false;
  }
  throw new ServerConfigError(`${name} must be true or false`);
}

function parseBackendUrl(raw: string): string {
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new ServerConfigError('BACKEND_API_URL must be a valid absolute URL');
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new ServerConfigError('BACKEND_API_URL must use http or https');
  }
  url.search = '';
  url.hash = '';
  return url.toString().replace(/\/$/, '');
}

export function parseApiTarget(env: NodeJS.ProcessEnv): ApiTarget {
  const raw = env.PREVIEW_API_TARGET?.trim().toLowerCase();
  if (raw === 'mock') {
    return 'mock';
  }
  if (raw && raw !== 'backend') {
    throw new ServerConfigError('PREVIEW_API_TARGET must be backend or mock');
  }
  // A Vercel preview has no staging API; default it to the mock BFF so a
  // branch deployment works without a production URL or Cognito secrets.
  if (!raw && env.NODE_ENV === 'production' && env.VERCEL_ENV === 'preview') {
    return 'mock';
  }
  return 'backend';
}

export function parseServerConfig(env: NodeJS.ProcessEnv): ServerConfig {
  const nodeEnv = env.NODE_ENV?.trim() || 'development';
  const apiTarget = parseApiTarget(env);
  const sessionStoreRaw = (env.SESSION_STORE?.trim() || 'memory').toLowerCase();
  if (sessionStoreRaw !== 'memory' && sessionStoreRaw !== 'dynamodb') {
    throw new ServerConfigError('SESSION_STORE must be memory or dynamodb');
  }

  const sessionCookieSecure = boolean(env, 'SESSION_COOKIE_SECURE', true);
  if (nodeEnv === 'production' && !sessionCookieSecure) {
    throw new ServerConfigError('SESSION_COOKIE_SECURE must stay on in production');
  }

  const sessionTableName = env.SESSION_TABLE_NAME?.trim() || null;
  if (sessionStoreRaw === 'dynamodb' && !sessionTableName) {
    throw new ServerConfigError('SESSION_TABLE_NAME is required when SESSION_STORE=dynamodb');
  }

  // The BFF holds no long-lived AWS keys (ADR-0015): DynamoDB access is an
  // in-request role assumption from the Vercel OIDC token. Missing the role ARN
  // would only surface as an opaque 503 at sign-in, so refuse to start.
  const sessionRoleArn = env.WEB_SESSION_ROLE_ARN?.trim() || null;
  if (sessionStoreRaw === 'dynamodb' && !sessionRoleArn) {
    throw new ServerConfigError('WEB_SESSION_ROLE_ARN is required when SESSION_STORE=dynamodb');
  }
  if (sessionRoleArn && !/^arn:aws[a-z-]*:iam::\d{12}:role\/.+$/.test(sessionRoleArn)) {
    throw new ServerConfigError('WEB_SESSION_ROLE_ARN must be an IAM role ARN');
  }

  // A preview mock deployment owns no production backend or Cognito secrets,
  // so only the real backend target requires them.
  const backendRaw = env.BACKEND_API_URL?.trim();
  const cognitoRegion =
    apiTarget === 'mock'
      ? (env.COGNITO_REGION?.trim() ?? '')
      : required(env, 'COGNITO_REGION');
  const refreshTokenDays = integer(env, 'AUTH_REFRESH_TOKEN_DAYS', 7, 1, 30);
  const backendApiUrl = backendRaw
    ? parseBackendUrl(backendRaw)
    : apiTarget === 'mock'
      ? ''
      : parseBackendUrl(required(env, 'BACKEND_API_URL'));

  const webLogRoleArn = env.WEB_LOG_ROLE_ARN?.trim() || null;
  const webLogGroup = env.WEB_LOG_GROUP?.trim() || null;
  const webLogStream = env.WEB_LOG_STREAM?.trim() || (webLogGroup ? webLogGroup.replace(/^\/aws\/finsight\//, '') + '-bff' : null);
  if (webLogRoleArn && !webLogGroup) {
    throw new ServerConfigError('WEB_LOG_GROUP is required when WEB_LOG_ROLE_ARN is set');
  }
  // If no dedicated log role is configured but we have the web runtime role,
  // use it for log forwarding too (the role grants both logs and sessions access).
  const effectiveWebLogRoleArn = webLogRoleArn || sessionRoleArn;

  return {
    nodeEnv,
    apiTarget,
    backendApiUrl,
    backendRequestTimeoutMs: integer(env, 'BACKEND_REQUEST_TIMEOUT_MS', 10_000, 500, 120_000),
    cognitoRegion,
    cognitoUserPoolId:
      apiTarget === 'mock'
        ? (env.COGNITO_USER_POOL_ID?.trim() ?? '')
        : required(env, 'COGNITO_USER_POOL_ID'),
    cognitoClientId:
      apiTarget === 'mock'
        ? (env.COGNITO_CLIENT_ID?.trim() ?? '')
        : required(env, 'COGNITO_CLIENT_ID'),
    sessionStore: sessionStoreRaw,
    sessionTableName,
    sessionRoleArn,
    sessionCookieName: env.SESSION_COOKIE_NAME?.trim() || 'finsight_session',
    sessionCookieSecure,
    sessionTtlSeconds: refreshTokenDays * 24 * 60 * 60,
    sessionRefreshAheadSeconds: integer(env, 'SESSION_REFRESH_AHEAD_SECONDS', 60, 0, 600),
    awsRegion: env.AWS_REGION?.trim() || cognitoRegion,
    webLogRoleArn,
    webLogGroup,
    webLogStream,
    effectiveWebLogRoleArn,
  };
}

let cached: ServerConfig | null = null;

export function getServerConfig(): ServerConfig {
  cached ??= parseServerConfig(process.env);
  return cached;
}

export function resetServerConfigForTests(): void {
  cached = null;
}
