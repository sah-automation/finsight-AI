import { readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';

import { describe, expect, it } from 'vitest';

import { BFF_LOG_FIELDS } from '@/lib/logging/bff-logger';

/**
 * Level 1 of three: a build-time static scan of every log call site.
 *
 * The scan fails the build when a call site names a field outside the eight
 * field allow-list, passes a bare value instead of a safe record, or embeds a
 * literal from the shared never-log deny-list. It cannot prove what a variable
 * contains at runtime; the bff-logger tests and the canary cover that level.
 */

const WEB_ROOT = path.resolve(process.cwd());
const SRC_ROOT = path.join(WEB_ROOT, 'src');
const NEVER_LOG_PATH = path.resolve(WEB_ROOT, '..', 'config', 'never_log.yaml');

/**
 * Read the shared deny-list rather than keeping a second copy in the web test.
 * The file is a flat YAML list under `deny_fields:`; parsing those entries
 * here means a new denied term automatically enters the static scan.
 */
function deniedLiteralMarkers(): string[] {
  const yaml = readFileSync(NEVER_LOG_PATH, 'utf8');
  const markers: string[] = [];
  let inDenyFields = false;
  for (const rawLine of yaml.split(/\r?\n/)) {
    const line = rawLine.trimEnd();
    if (/^deny_fields:\s*$/.test(line)) {
      inDenyFields = true;
      continue;
    }
    if (!inDenyFields) continue;
    if (/^[A-Za-z_][\w-]*:\s*/.test(line)) break;
    const match = /^\s*-\s+(.+?)\s*$/.exec(line);
    if (match?.[1]) {
      markers.push(match[1].replace(/^['"]|['"]$/g, '').toLowerCase());
    }
  }
  return markers;
}

const DENIED_LITERAL_MARKERS = deniedLiteralMarkers();

const LOG_CALL_PATTERN = /(?:console\.(?:log|info|warn|error|debug)|emitBffLog)\s*\(/g;
const ALLOWED_IDENTIFIER_ARGUMENTS = new Set(['record', 'logRecord', 'safeRecord', 'safe', 'line']);

interface LogCall {
  readonly file: string;
  readonly line: number;
  readonly args: string;
}

function sourceFiles(root: string): string[] {
  const files: string[] = [];
  for (const entry of readdirSync(root)) {
    const full = path.join(root, entry);
    const stats = statSync(full);
    if (stats.isDirectory()) {
      if (entry === 'node_modules' || entry === '.next') continue;
      files.push(...sourceFiles(full));
      continue;
    }
    if (!/\.(ts|tsx)$/.test(entry)) continue;
    if (/\.test\.(ts|tsx)$/.test(entry)) continue;
    files.push(full);
  }
  return files;
}

/** Extract balanced parentheses so nested calls stay in one argument string. */
function balancedArguments(source: string, openIndex: number): { args: string; end: number } {
  let depth = 0;
  let quote: string | null = null;
  let escaped = false;
  for (let index = openIndex; index < source.length; index += 1) {
    const char = source[index]!;
    if (quote) {
      if (escaped) {
        escaped = false;
      } else if (char === '\\') {
        escaped = true;
      } else if (char === quote) {
        quote = null;
      }
      continue;
    }
    if (char === "'" || char === '"' || char === '`') {
      quote = char;
      continue;
    }
    if (char === '(') depth += 1;
    if (char === ')') {
      depth -= 1;
      if (depth === 0) {
        return { args: source.slice(openIndex + 1, index), end: index };
      }
    }
  }
  throw new Error('Unbalanced log call parentheses');
}

function findLogCalls(file: string): LogCall[] {
  const source = readFileSync(file, 'utf8');
  const calls: LogCall[] = [];
  LOG_CALL_PATTERN.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = LOG_CALL_PATTERN.exec(source)) !== null) {
    const before = source.slice(Math.max(0, match.index - 24), match.index);
    // A function declaration is not a call site; its parameter list is not
    // a log payload.
    if (/function\s*$/.test(before)) {
      continue;
    }
    const open = match.index + match[0].length - 1;
    const { args } = balancedArguments(source, open);
    const line = source.slice(0, match.index).split('\n').length;
    calls.push({ file: path.relative(WEB_ROOT, file), line, args });
  }
  return calls;
}

/** Split top-level arguments on commas outside brackets, braces and strings. */
function topLevelArguments(args: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let quote: string | null = null;
  let escaped = false;
  let start = 0;
  for (let index = 0; index < args.length; index += 1) {
    const char = args[index]!;
    if (quote) {
      if (escaped) {
        escaped = false;
      } else if (char === '\\') {
        escaped = true;
      } else if (char === quote) {
        quote = null;
      }
      continue;
    }
    if (char === "'" || char === '"' || char === '`') {
      quote = char;
      continue;
    }
    if ('([{'.includes(char)) depth += 1;
    if (')]}'.includes(char)) depth -= 1;
    if (char === ',' && depth === 0) {
      parts.push(args.slice(start, index).trim());
      start = index + 1;
    }
  }
  const tail = args.slice(start).trim();
  if (tail) parts.push(tail);
  return parts;
}

function violationsForCall(call: LogCall): string[] {
  const problems: string[] = [];
  const args = topLevelArguments(call.args);

  for (const arg of args) {
    const isString = /^(['"`]).*\1$/s.test(arg);
    const isPrimitive = /^(?:true|false|null|undefined|-?\d+(?:\.\d+)?)$/.test(arg);
    const isObject = arg.startsWith('{') && arg.endsWith('}');
    const isSafeWrapper =
      /^JSON\.stringify\(/.test(arg) || /^buildBffLogRecord\(/.test(arg);
    const isAllowedIdentifier = ALLOWED_IDENTIFIER_ARGUMENTS.has(arg);
    if (!isString && !isPrimitive && !isObject && !isSafeWrapper && !isAllowedIdentifier) {
      problems.push(`bare value passed to log call: ${arg.slice(0, 60)}`);
    }

    // Only a top-level object literal is a log payload; keys inside a builder
    // call are inputs that buildBffLogRecord hashes/renames and the runtime
    // allow-list checks.
    if (isObject) {
      const keyPattern = /(?:^|[{,(\s])([A-Za-z_$][\w$]*)\s*:/g;
      let keyMatch: RegExpExecArray | null;
      while ((keyMatch = keyPattern.exec(arg)) !== null) {
        const key = keyMatch[1]!;
        if (!(BFF_LOG_FIELDS as readonly string[]).includes(key)) {
          problems.push(`forbidden field "${key}"`);
        }
      }
    }
  }

  // No literal may carry a denied content marker.
  const literalPattern = /(['"`])((?:\\.|(?!\1).)*)\1/gs;
  let literalMatch: RegExpExecArray | null;
  while ((literalMatch = literalPattern.exec(call.args)) !== null) {
    const literal = literalMatch[2]!.toLowerCase();
    for (const marker of DENIED_LITERAL_MARKERS) {
      if (literal.includes(marker)) {
        problems.push(`denied literal "${marker}"`);
      }
    }
  }

  return problems;
}

describe('static never-log scan', () => {
  it('shares the deny-list path with the Python backend', () => {
    const yaml = readFileSync(NEVER_LOG_PATH, 'utf8');
    expect(yaml).toContain('version: 1');
    expect(yaml).toContain('deny_fields:');
  });

  it('finds no forbidden field, bare value or denied literal in any log call', () => {
    const violations = sourceFiles(SRC_ROOT).flatMap((file) =>
      findLogCalls(file).flatMap((call) =>
        violationsForCall(call).map((problem) => `${call.file}:${call.line} ${problem}`),
      ),
    );

    expect(violations, violations.join('\n')).toEqual([]);
  });
});
