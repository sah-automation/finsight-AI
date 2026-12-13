"""Composition helpers for the state-store seam.

Adapter modules are imported lazily so this composition helper stays importable
without pulling boto3 into every entrypoint (see the import-linter contract).
"""

from __future__ import annotations

import importlib
from typing import Any


def _adapter_class(module_path: str, class_name: str) -> Any:
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def build_state_store(*args: Any, **kwargs: Any) -> Any:
    provided = kwargs.get('state_store') or kwargs.get('store')
    if provided is not None:
        return provided
    try:
        S3StateStore = _adapter_class(
            'finsight.adapters.state_store.s3_state_store', 'S3StateStore'
        )
        return S3StateStore(*args, **kwargs)
    except ValueError:
        # No documents bucket configured (for example a local unit-test config):
        # fall back to the process-local store.
        pass
    except Exception as exc:
        # Non-ValueError (e.g. missing bucket, permission denied) must
        # not be swallowed — a misconfigured durable store must fail
        # the step so Step Functions retries rather than silently
        # using in-memory state.
        raise RuntimeError('Failed to construct S3StateStore') from exc
    try:
        InMemoryStateStore = _adapter_class(
            'finsight.adapters.state_store.in_memory_state_store', 'InMemoryStateStore'
        )
        return InMemoryStateStore(*args, **kwargs)
    except Exception:
        return None


def build_in_memory_state_store(*args: Any, **kwargs: Any) -> Any:
    InMemoryStateStore = _adapter_class(
        'finsight.adapters.state_store.in_memory_state_store', 'InMemoryStateStore'
    )
    return InMemoryStateStore(*args, **kwargs)


def get_state_store(*args: Any, **kwargs: Any) -> Any:
    if args or kwargs:
        return build_state_store(*args, **kwargs)
    return build_state_store()


__all__ = ['build_in_memory_state_store', 'build_state_store', 'get_state_store']
