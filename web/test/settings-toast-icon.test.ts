/**
 * Settings confirmation toasts draw a 24-unit check path. Without a viewBox
 * the SVG viewport stays 16x16 and the tick is clipped at the bottom.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { findRepoRoot } from './support/files';

const SETTINGS_PANES = ['pane-users.tsx', 'pane-profile.tsx'];

describe('settings inline SVG icons', () => {
  it('declares a viewBox on every inline SVG so 24-unit paths are not clipped', () => {
    const root = findRepoRoot();
    for (const pane of SETTINGS_PANES) {
      const source = readFileSync(join(root, 'web/src/app/(app)/settings', pane), 'utf8');
      const tags = source.match(/<svg\b[^>]*>/g) ?? [];
      expect(tags.length, `${pane} should contain inline SVGs`).toBeGreaterThan(0);
      for (const tag of tags) {
        expect(tag, `${pane}: ${tag}`).toContain('viewBox');
      }
    }
  });
});
