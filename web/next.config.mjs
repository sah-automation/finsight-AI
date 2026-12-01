/**
 * A preview may point at the mock BFF; a production build may not.
 *
 * `PREVIEW_API_TARGET=mock` is how a Vercel preview selects the canned BFF
 * adapter. The same variable reaching a production deployment would replace
 * the live API, so the build fails instead. Exported for the guard test.
 *
 * @param {NodeJS.ProcessEnv} env
 */
export function assertPreviewTarget(env = process.env) {
  const raw = env.PREVIEW_API_TARGET?.trim().toLowerCase();
  if (raw && raw !== 'backend' && raw !== 'mock') {
    throw new Error('PREVIEW_API_TARGET must be "backend" or "mock"');
  }
  const isPreviewDeployment = env.VERCEL_ENV === 'preview';
  const isProductionBuild = env.NODE_ENV === 'production' && !isPreviewDeployment;
  if (raw === 'mock' && isProductionBuild) {
    throw new Error(
      'PREVIEW_API_TARGET=mock is only allowed in preview deployments; ' +
        'a production build must target the real backend',
    );
  }
}

assertPreviewTarget();

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  reactStrictMode: true,
  poweredByHeader: false,
  serverExternalPackages: ['amazon-cognito-identity-js'],
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'no-referrer' },
          { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
        ],
      },
    ];
  },
};

export default nextConfig;
