import { describe, expect, it } from 'vitest';

// The Next config is plain JavaScript with no declaration file; the build guard
// is still imported directly so the test exercises the shipped implementation.
// @ts-expect-error - next.config.mjs is untyped JavaScript
import { assertPreviewTarget } from '../../../next.config.mjs';

function env(overrides: Record<string, string | undefined> = {}): NodeJS.ProcessEnv {
  return overrides as NodeJS.ProcessEnv;
}

describe('preview API target build guard', () => {
  it('allows the mock target in a preview deployment', () => {
    expect(() =>
      assertPreviewTarget(
        env({ NODE_ENV: 'production', VERCEL_ENV: 'preview', PREVIEW_API_TARGET: 'mock' }),
      ),
    ).not.toThrow();
  });

  it('fails a production build when the mock target is selected', () => {
    expect(() =>
      assertPreviewTarget(
        env({ NODE_ENV: 'production', VERCEL_ENV: 'production', PREVIEW_API_TARGET: 'mock' }),
      ),
    ).toThrow(/only allowed in preview/);
  });

  it('fails a non-Vercel production build when the mock target is selected', () => {
    expect(() =>
      assertPreviewTarget(env({ NODE_ENV: 'production', PREVIEW_API_TARGET: 'mock' })),
    ).toThrow(/only allowed in preview/);
  });

  it('allows a production build against the real backend', () => {
    expect(() =>
      assertPreviewTarget(
        env({ NODE_ENV: 'production', VERCEL_ENV: 'production', PREVIEW_API_TARGET: 'backend' }),
      ),
    ).not.toThrow();
    expect(() => assertPreviewTarget(env({ NODE_ENV: 'production' }))).not.toThrow();
  });

  it('fails loudly on an unknown target', () => {
    expect(() => assertPreviewTarget(env({ PREVIEW_API_TARGET: 'staging' }))).toThrow(
      /backend.*mock/,
    );
  });
});
