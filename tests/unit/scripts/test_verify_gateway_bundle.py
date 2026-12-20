"""Tests for the gateway bundle import verifier.

The prod gateway outage (litellm >= 1.113 lazily imports ``litellm.proxy.*``
from its core completion path while gateway.zip excluded the proxy tree) is
only caught by *driving the real call path*. These tests drive the verifier's
probe against fake bundles that mimic both verdicts, hermetically and without
network access: the probe uses a locally-invalid model string, so litellm
fails before any provider call — but only after the lazy proxy imports run.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

SCRIPT_PATH = Path(__file__).resolve().parents[3] / 'scripts' / 'verify_gateway_bundle.py'


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location('verify_gateway_bundle', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_fake_litellm(bundle: Path, body: str) -> Path:
    (bundle / 'litellm').mkdir(parents=True, exist_ok=True)
    (bundle / 'litellm' / '__init__.py').write_text(body, encoding='utf-8')
    return bundle


def test_probe_flags_wrapped_proxy_module_error(tmp_path: Path) -> None:
    """A bundle whose call path dies on a litellm.proxy import fails the probe."""
    module = _load_script()
    bundle = _write_fake_litellm(
        tmp_path / 'bundle',
        """
def completion(**kwargs):
    try:
        from litellm.proxy.openai_files_endpoints import common_utils  # noqa: F401
    except ModuleNotFoundError as inner:
        raise RuntimeError('gateway call failed: wrapped') from inner

def aembedding(**kwargs):
    raise ValueError('local failure')
""",
    )

    result = module.run_probe(bundle, python=sys.executable)
    problems = module.parse_problems(result.stdout)

    assert problems, f'probe missed the proxy module error: {result.stdout!r}'
    assert any('litellm.proxy' in problem for problem in problems)


def test_probe_passes_when_only_local_errors_occur(tmp_path: Path) -> None:
    """A bundle that fails only on the invalid local model passes the probe."""
    module = _load_script()
    bundle = _write_fake_litellm(
        tmp_path / 'bundle',
        """
def completion(**kwargs):
    raise ValueError('LLM Provider NOT provided (local)')

async def aembedding(**kwargs):
    raise ValueError('LLM Provider NOT provided (local)')
""",
    )

    result = module.run_probe(bundle, python=sys.executable)
    problems = module.parse_problems(result.stdout)

    assert not problems, f'unexpected probe failures: {problems}'
    assert 'PROBE_DONE' in result.stdout


def test_probe_missing_done_marker_is_a_failure(tmp_path: Path) -> None:
    """A probe that crashes before finishing (e.g. broken import) fails loudly."""
    module = _load_script()
    bundle = _write_fake_litellm(
        tmp_path / 'bundle',
        """
raise ImportError('simulated broken bundle import')
""",
    )

    result = module.run_probe(bundle, python=sys.executable)
    problems = module.parse_problems(result.stdout, stderr=result.stderr)

    assert problems, 'a crashing probe must not pass'
