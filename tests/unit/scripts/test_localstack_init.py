"""Tests for the LocalStack bootstrap used by the live Settings e2e guard."""

from __future__ import annotations

from pathlib import Path

INIT_SCRIPT = Path(__file__).parent.parent.parent.parent / 'infra' / 'localstack' / 'init.sh'


def test_metering_table_has_the_sort_key_the_read_adapter_queries() -> None:
    script = INIT_SCRIPT.read_text()

    assert 'AttributeName=sk,AttributeType=S' in script
    assert 'AttributeName=sk,KeyType=RANGE' in script
