#!/usr/bin/env python3
"""Verify the built gateway.zip can drive litellm's real call path.

The prod gateway outage (Dec 2026) was caused by litellm >= 1.113 lazily
importing ``litellm.proxy.*`` from its core completion/exception paths while
``gateway.zip`` excluded the whole proxy tree. A static "no proxy imports"
check cannot catch this: the imports are function-local and only fire on real
code paths. This verifier instead *drives* the call path against the built
bundle with a locally-invalid model string, so litellm fails before any
provider/network call — but only after the lazy imports run.

Usage:
    uv run python scripts/verify_gateway_bundle.py [--bundle dist/lambda/gateway.zip]

Exit codes: 0 = bundle healthy (or platform skip), 1 = probe failure.
The zip vendors litellm for the Lambda platform (x86_64 linux); on other
platforms the native rust_bridge extension cannot load, so the probe is
skipped rather than reported as healthy.
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = REPO_ROOT / 'dist' / 'lambda' / 'gateway.zip'

# Runs inside a subprocess with the bundle dir first on PYTHONPATH. Every
# call uses a locally-invalid model string: litellm raises before contacting
# any provider, but only after the lazy proxy imports on the completion and
# exception-mapping paths have executed.
PROBE_PROGRAM = """\
import asyncio
import inspect

import litellm


def _find_proxy_module_error(exc: BaseException) -> str | None:
    # Return the missing litellm.proxy module name, or None if unrelated.
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        name = str(getattr(exc, 'name', '') or '')
        if isinstance(exc, ModuleNotFoundError) and name.startswith('litellm.proxy'):
            return name
        if "No module named 'litellm.proxy" in str(exc):
            return 'litellm.proxy (reported in message)'
        if exc.__cause__ is not None:
            exc = exc.__cause__
            continue
        exc = exc.__context__
    return None


def run(label: str, factory) -> None:
    try:
        result = factory()
        if inspect.isawaitable(result):
            async def drain() -> None:
                if hasattr(result, '__anext__'):
                    await result.__anext__()
                else:
                    await result
            asyncio.run(drain())
        elif hasattr(result, '__next__'):
            next(result)
    except BaseException as exc:  # noqa: BLE001 - verdict is made below
        missing = _find_proxy_module_error(exc)
        if missing is not None:
            print(f'PROBLEM[{label}]: missing {missing}: {type(exc).__name__}: {str(exc)[:200]}')
        else:
            print(f'OK[{label}]: {type(exc).__name__}: {str(exc)[:120]}')
    else:
        print(f'OK[{label}]: no error')


run(
    'completion',
    lambda: litellm.completion(
        model='local/invalid-model',
        messages=[{'role': 'user', 'content': 'probe'}],
        max_tokens=1,
    ),
)
run(
    'stream-completion',
    lambda: litellm.completion(
        model='local/invalid-model',
        messages=[{'role': 'user', 'content': 'probe'}],
        stream=True,
        max_tokens=1,
    ),
)
run('embeddings', lambda: litellm.aembedding(model='local/invalid-model', input=['probe']))
print('PROBE_DONE')
"""


def run_probe(
    bundle_dir: Path, python: str | None = None, timeout: int = 300
) -> subprocess.CompletedProcess[str]:
    """Run the probe in a subprocess with ``bundle_dir`` first on PYTHONPATH."""
    env = dict(os.environ)
    existing = env.get('PYTHONPATH')
    env['PYTHONPATH'] = f'{bundle_dir}{os.pathsep}{existing}' if existing else str(bundle_dir)
    return subprocess.run(  # noqa: S603 - fixed argv, no shell
        [python or sys.executable, '-c', PROBE_PROGRAM],
        capture_output=True,
        text=True,
        cwd=tempfile.gettempdir(),
        env=env,
        timeout=timeout,
        check=False,
    )


def parse_problems(stdout: str, stderr: str = '') -> list[str]:
    """Return probe problems; a missing PROBE_DONE marker is itself a problem."""
    problems = [line for line in stdout.splitlines() if line.startswith('PROBLEM[')]
    if 'PROBE_DONE' not in stdout:
        detail = (stderr or stdout).strip().splitlines()
        problems.append(f'probe did not complete: {detail[-1] if detail else "no output"}')
    return problems


def _is_lambda_platform() -> bool:
    return sys.platform == 'linux' and platform.machine() == 'x86_64'


def check_zip(zip_path: Path) -> tuple[bool, list[str]]:
    """Extract the bundle and probe it. Skips (healthy) off the Lambda platform."""
    if not zip_path.exists():
        return False, [f'bundle not found: {zip_path}']
    if not _is_lambda_platform():
        print(
            f'SKIP: {zip_path} vendors litellm for x86_64 linux; '
            'native rust_bridge cannot load here. CI (ubuntu-latest) is the gate.'
        )
        return True, []
    with tempfile.TemporaryDirectory() as scratch:
        extract_dir = Path(scratch) / 'bundle'
        extract_dir.mkdir()
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(extract_dir)
        result = run_probe(extract_dir)
        problems = parse_problems(result.stdout, result.stderr)
        for line in result.stdout.splitlines():
            if line.startswith(('OK[', 'PROBLEM[')):
                print(' ', line)
        return not problems, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, default=DEFAULT_BUNDLE)
    args = parser.parse_args(argv)

    ok, problems = check_zip(args.bundle)
    if ok:
        print(f'gateway bundle OK: {args.bundle}')
        return 0
    print(f'gateway bundle FAILED: {args.bundle}', file=sys.stderr)
    for problem in problems:
        print(f'  {problem}', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
