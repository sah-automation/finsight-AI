import type { Result } from 'axe-core';
import { expect } from 'vitest';
import { axe } from 'vitest-axe';

/**
 * Shared assertions for the component a11y gate (`phase2_spec.md` §5.5).
 *
 * The gate is **zero serious or critical axe violations** per component;
 * moderate and minor findings are reported by axe but do not fail the build,
 * exactly as the spec words the gate.
 */

const BLOCKING_IMPACTS: ReadonlySet<string> = new Set(['critical', 'serious']);

/** One readable line per blocking violation, for the assertion diff. */
function describeViolation(violation: Result): string {
  const target = violation.nodes[0]?.target.join(' ') ?? '(no node)';
  return `${violation.impact}: ${violation.id} — ${violation.help} [${target}]`;
}

/** The blocking subset of an axe run. */
export function blockingViolations(violations: readonly Result[]): Result[] {
  return violations.filter((violation) =>
    BLOCKING_IMPACTS.has(violation.impact ?? ''),
  );
}

/**
 * Runs axe over `container` and fails when any violation is serious or
 * critical. Moderate/minor findings stay visible in the diff when a blocking
 * one exists, so a failure shows the whole picture.
 */
export async function expectNoSeriousViolations(container: Element): Promise<void> {
  const results = await axe(container);
  const blocking = blockingViolations(results.violations);
  expect(
    blocking.map(describeViolation),
    'axe must report zero serious or critical violations',
  ).toEqual([]);
}
