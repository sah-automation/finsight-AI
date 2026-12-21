"""Active-switch collection tests (Config Switch Guide rules 8 and 10)."""

from __future__ import annotations

from finsight.core.config import load_config
from finsight.core.config.active_switches import collect_active_switch_values
from finsight.core.config.models import SwitchesConfig


def test_collects_every_switches_config_field() -> None:
    """Every field in the flat switches model must appear in the active values."""
    config = load_config('test')

    values = collect_active_switch_values(config)

    missing = sorted(set(SwitchesConfig.model_fields) - set(values))
    assert not missing, f'missing active switch values: {missing}'


def test_collects_non_flat_switch_fields() -> None:
    """Switches declared outside the flat model must also be visible."""
    config = load_config('test')

    values = collect_active_switch_values(config)

    assert values['question_flow.structured_blocks_enabled'] is False
    assert values['question_flow.understand_mode'] == 'rules_then_model'
    assert 'models.prompt_cache_enabled' in values
    assert 'models.backup_request_enabled' in values
    if config.database is not None:
        assert 'database.rds_proxy_enabled' in values
    assert 'metric_normalization.enabled' in values


def test_collects_do_not_include_credentials() -> None:
    """Switch telemetry must never carry signing keys or database passwords."""
    config = load_config('test')

    values = collect_active_switch_values(config)

    serialized = repr(values)
    assert 'signing_key' not in serialized
    assert 'password' not in serialized
    assert 'database_url' not in serialized


def test_collects_plain_config_mapping() -> None:
    """A dict-shaped config is supported for tests and lightweight entrypoints."""
    values = collect_active_switch_values(
        {
            'switches': {'parallel_steps': True},
            'question_flow': {
                'structured_blocks_enabled': True,
                'understand_mode': 'model_only',
            },
            'database': {'rds_proxy_enabled': False},
            'lambda_': {'snapstart_enabled': True},
            'metric_normalization': {'enabled': False},
        }
    )

    assert values['parallel_steps'] is True
    assert values['question_flow.structured_blocks_enabled'] is True
    assert values['question_flow.understand_mode'] == 'model_only'
    assert values['database.rds_proxy_enabled'] is False
    assert values['lambda_.snapstart_enabled'] is True
    assert values['metric_normalization.enabled'] is False
