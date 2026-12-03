import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { customProperties, parseRules } from '../support/css';
import { findRepoRoot } from '../support/files';

/**
 * Explicit WCAG 2.2 AA contrast checks for the pairs the accessibility gate
 * calls out (phase2_spec §5.5): **chart colours** and the **evidence
 * highlight**, plus the text pairings the charts and badges paint with.
 *
 * The ratios are computed from the shared token source
 * (`prototype/styles.css`, mirrored by `web/src/app/globals.css`), so a token
 * edit that breaks contrast fails here; axe in the browser re-checks the real
 * rendered pages (`test/a11y/screens.spec.ts`).
 *
 * Thresholds: 4.5:1 for normal text (1.4.3), 3:1 for graphical objects and
 * focus indicators that must be identifiable (1.4.11).
 */

const REPO_ROOT = findRepoRoot();
const PROTOTYPE_CSS = join(REPO_ROOT, 'prototype', 'styles.css');
const APP_CSS = join(REPO_ROOT, 'web', 'src', 'app', 'globals.css');

const prototypeTokens = customProperties(
  parseRules(readFileSync(PROTOTYPE_CSS, 'utf8')),
  (selector) => selector.includes(':root'),
);
const appTokens = customProperties(parseRules(readFileSync(APP_CSS, 'utf8')), (selector) =>
  selector.includes(':root'),
);

function tokenColour(tokens: Map<string, string>, name: string): string {
  const value = tokens.get(name);
  if (!value) throw new Error(`token ${name} is not declared`);
  return value;
}

/** WCAG relative luminance of a `#rgb` / `#rrggbb` colour. */
function luminance(hex: string): number {
  const digits = hex.replace('#', '');
  const full =
    digits.length === 3
      ? digits
          .split('')
          .map((char) => char + char)
          .join('')
      : digits;
  if (!/^[0-9a-f]{6}$/i.test(full)) throw new Error(`not a hex colour: ${hex}`);
  const channels = [0, 2, 4].map((offset) => parseInt(full.slice(offset, offset + 2), 16) / 255);
  const linear = channels.map((channel) =>
    channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
  );
  const [red = 0, green = 0, blue = 0] = linear;
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

/** WCAG contrast ratio between two hex colours (1..21). */
export function contrastRatio(foreground: string, background: string): number {
  const fg = luminance(foreground);
  const bg = luminance(background);
  const [lighter, darker] = fg >= bg ? [fg, bg] : [bg, fg];
  return (lighter + 0.05) / (darker + 0.05);
}

/** `foreground` on `background` must clear `minimum` (default AA text). */
function expectContrast(
  foreground: string,
  background: string,
  minimum: number,
  context: string,
): void {
  const ratio = contrastRatio(foreground, background);
  expect(
    Number(ratio.toFixed(2)),
    `${context}: ${foreground} on ${background} must reach ${minimum}:1`,
  ).toBeGreaterThanOrEqual(minimum);
}

const colour = (name: string): string => tokenColour(appTokens, name);

describe('the app token source mirrors the prototype colours', () => {
  it('declares every colour the contrast checks below read', () => {
    const required = [
      '--bg-canvas',
      '--bg-surface',
      '--bg-subtle',
      '--bg-inverse',
      '--text-primary',
      '--text-secondary',
      '--text-muted',
      '--text-inverse',
      '--accent',
      '--focus-ring',
      '--highlight',
      '--positive',
      '--negative',
      '--warning',
      '--info',
    ];
    for (const name of required) {
      expect(appTokens.get(name), `${name} missing from globals.css`).toBeDefined();
      expect(prototypeTokens.get(name), `${name} missing from prototype/styles.css`).toBeDefined();
      expect(colour(name).toLowerCase()).toBe(
        tokenColour(prototypeTokens, name).toLowerCase(),
      );
    }
  });
});

describe('chart colours meet WCAG AA (1.4.3 text, 1.4.11 graphics)', () => {
  it('series/accent graphics are identifiable against every chart surface', () => {
    // Line, bar and breakdown marks are drawn with `--accent`; a reader must
    // be able to tell the mark from the plot background (3:1, 1.4.11).
    expectContrast(colour('--accent'), colour('--bg-surface'), 3, 'series on plot surface');
    expectContrast(colour('--accent'), colour('--bg-canvas'), 3, 'series on canvas');
    // Variance bars encode favourable/unfavourable with positive/negative.
    expectContrast(colour('--positive'), colour('--bg-surface'), 3, 'favourable bar');
    expectContrast(colour('--negative'), colour('--bg-surface'), 3, 'unfavourable bar');
    // The focus ring on every figure a keyboard user tabs to.
    expectContrast(colour('--focus-ring'), colour('--bg-surface'), 3, 'focus ring on surface');
    expectContrast(colour('--focus-ring'), colour('--bg-canvas'), 3, 'focus ring on canvas');
  });

  it('every text the charts print clears 4.5:1 on the plot background', () => {
    // Point value labels and axis ticks use text-primary / text-muted.
    expectContrast(colour('--text-primary'), colour('--bg-surface'), 4.5, 'value labels');
    expectContrast(colour('--text-muted'), colour('--bg-surface'), 4.5, 'axis tick labels');
    expectContrast(colour('--text-primary'), colour('--bg-canvas'), 4.5, 'value labels on canvas');
    expectContrast(colour('--text-muted'), colour('--bg-canvas'), 4.5, 'axis labels on canvas');
    // UI_STANDARDS §5.4: text-secondary, never text-muted, on bg-subtle.
    expectContrast(colour('--text-secondary'), colour('--bg-subtle'), 4.5, 'secondary on subtle');
    expectContrast(colour('--text-primary'), colour('--bg-subtle'), 4.5, 'primary on subtle');
    expectContrast(colour('--text-inverse'), colour('--bg-inverse'), 4.5, 'inverse text');
  });

  it('badge and notice tones clear 4.5:1 on their own subtle backgrounds', () => {
    expectContrast(colour('--positive'), colour('--positive-subtle'), 4.5, 'Favorable badge');
    expectContrast(colour('--negative'), colour('--negative-subtle'), 4.5, 'Unfavorable badge');
    expectContrast(colour('--warning'), colour('--warning-subtle'), 4.5, 'Updating badge');
    expectContrast(colour('--info'), colour('--info-subtle'), 4.5, 'Estimated badge');
    // …and on the plain surfaces they are also drawn on.
    expectContrast(colour('--positive'), colour('--bg-surface'), 4.5, 'positive text');
    expectContrast(colour('--negative'), colour('--bg-surface'), 4.5, 'negative text');
    expectContrast(colour('--warning'), colour('--bg-surface'), 4.5, 'warning text');
    expectContrast(colour('--info'), colour('--bg-surface'), 4.5, 'info text');
  });

  it('chart gridlines stay visible (decorative, so 1.4.11 does not apply)', () => {
    // Gridlines are not required to read the chart — every value is printed —
    // but a ratio of 1.0 would make them invisible.
    expectContrast(colour('--border-subtle'), colour('--bg-surface'), 1.2, 'gridline');
    expectContrast(colour('--border-strong'), colour('--bg-surface'), 1.2, 'zero line');
  });
});

describe('the evidence highlight meets WCAG AA', () => {
  it('cited text on the highlight clears 4.5:1', () => {
    // `<mark class="bg-highlight">` renders the excerpt in `--text-primary`
    // over `--highlight`; this is the 1.4.3 check for the quoted sentence.
    expectContrast(colour('--text-primary'), colour('--highlight'), 4.5, 'highlighted excerpt');
    // The same sentence before/after the highlight (page surface).
    expectContrast(colour('--text-primary'), colour('--bg-surface'), 4.5, 'excerpt on surface');
    expectContrast(colour('--text-primary'), colour('--bg-canvas'), 4.5, 'excerpt on canvas');
  });

  it('the highlight itself is visibly different from the surface', () => {
    // Not a WCAG ratio — the highlight is supplementary to the text — but a
    // token edit that made it white would silently remove the evidence mark.
    expect(
      Number(contrastRatio(colour('--highlight'), colour('--bg-surface')).toFixed(2)),
      'the evidence highlight must be distinguishable from the page',
    ).toBeGreaterThanOrEqual(1.1);
  });
});
