"""Composition wiring test: ingestion step workers receive the tracing port (#499)."""

from __future__ import annotations

from finsight.adapters.tracing.disabled_tracer import DisabledTracer
from finsight.composition import build_container
from finsight.core.config.loader import load_config

STEP_KEYS = ('read', 'delta', 'chunk', 'embed', 'save', 'cascade')


def test_container_injects_tracing_into_every_step_worker() -> None:
    container = build_container(config=load_config('test'))
    tracer = container.tracing
    assert tracer is not None

    workers = container.step_functions_worker_set
    for key in STEP_KEYS:
        worker = workers[key]
        assert getattr(worker, '_tracing', None) is tracer, f'{key} worker missing tracing'


def test_container_injects_tracing_into_the_pipeline_worker() -> None:
    container = build_container(config=load_config('test'))

    pipeline = container.step_functions_worker_set['pipeline']

    assert getattr(pipeline, '_tracing', None) is container.tracing


def test_explicit_tracer_wins_over_the_built_one() -> None:
    tracer = DisabledTracer()
    container = build_container(config=load_config('test'), tracing=tracer)

    assert container.tracing is tracer
    assert container.step_functions_worker_set['chunk']._tracing is tracer
    assert container.step_functions_worker_set['pipeline']._tracing is tracer
