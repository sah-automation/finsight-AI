"""Composition wiring: ingestion reader routes by format (issue #566)."""

from __future__ import annotations

from finsight.adapters.readers.format_reader_selector import FormatReaderSelector
from finsight.adapters.readers.page_router import PageRouter
from finsight.composition.container import build_step_functions_worker_set
from finsight.core.config.loader import load_config


def _read_worker(config: object) -> object:
    workers = build_step_functions_worker_set(config=config)
    return workers['read']


def test_read_worker_uses_format_reader_selector_by_default() -> None:
    config = load_config('test')

    reader = _read_worker(config)._reader()

    assert isinstance(reader, FormatReaderSelector)


def test_read_worker_falls_back_to_page_router_when_format_routing_disabled() -> None:
    config = load_config('test')
    ingestion = config.ingestion.model_copy(update={'format_routing_enabled': False})
    config = config.model_copy(update={'ingestion': ingestion})

    reader = _read_worker(config)._reader()

    assert isinstance(reader, PageRouter)
