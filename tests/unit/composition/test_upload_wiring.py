"""Tests that the upload flow receives tracing through the composition root."""

from __future__ import annotations

from typing import Any

from finsight.adapters.tracing.disabled_tracer import DisabledTracer
from finsight.adapters.tracing.tracing_adapter import TracingAdapter
from finsight.application.ingest_document import UploadDocument
from finsight.composition import build_container, build_tracing
from finsight.core.config.loader import load_config


def _application_use_case(container: Any) -> Any:
    wrapper = container.upload_use_case
    return getattr(wrapper, 'use_case', wrapper)


def test_upload_use_case_receives_the_container_tracing_adapter() -> None:
    container = build_container(config=load_config('test'))
    use_case = _application_use_case(container)

    assert isinstance(use_case, UploadDocument)
    assert use_case._tracing is not None
    assert use_case._tracing is container.tracing
    assert isinstance(use_case._tracing, TracingAdapter)


def test_upload_use_case_receives_the_disabled_tracer_when_switched_off() -> None:
    config = load_config('test')
    switches = config.switches.model_copy(update={'detailed_tracing_enabled': False})
    container = build_container(config=config.model_copy(update={'switches': switches}))
    use_case = _application_use_case(container)

    assert isinstance(use_case, UploadDocument)
    assert isinstance(use_case._tracing, DisabledTracer)


def test_upload_use_case_overrides_a_caller_supplied_tracing_alias() -> None:
    injected = build_tracing(config=load_config('test'))
    container = build_container(config=load_config('test'), tracing=injected)
    use_case = _application_use_case(container)

    assert use_case._tracing is injected
