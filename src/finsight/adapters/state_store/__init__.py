"""State-store adapters (in-memory default and durable S3)."""

from __future__ import annotations

from .in_memory_state_store import (
    ContextStoreImpl,
    InMemoryContextStore,
    InMemoryPipelineStateStore,
    InMemoryRunStateStore,
    InMemoryStateStore,
    InMemoryStepStateStore,
    StateStoreImpl,
)
from .s3_state_store import S3StateStore

DurableStateStore = S3StateStore
PipelineStateStore = S3StateStore
StepStateStore = S3StateStore

__all__ = [
    'ContextStoreImpl',
    'DurableStateStore',
    'InMemoryContextStore',
    'InMemoryPipelineStateStore',
    'InMemoryRunStateStore',
    'InMemoryStateStore',
    'InMemoryStepStateStore',
    'PipelineStateStore',
    'S3StateStore',
    'StateStoreImpl',
    'StepStateStore',
]
