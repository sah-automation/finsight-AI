import 'server-only';

/** Short-lived AWS credentials returned by STS. */
export interface StsCredentials {
  accessKeyId: string;
  secretAccessKey: string;
  sessionToken: string;
  expiration: Date;
}

/** Exchange a Vercel OIDC token for temporary AWS credentials via STS. */
export async function assumeRoleWithWebIdentity(
  token: string,
  roleArn: string,
  region: string,
): Promise<StsCredentials> {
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
