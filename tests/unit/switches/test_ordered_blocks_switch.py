"""Switch test for source_viewer.ordered_blocks.

Owner: Sonu Gupta. Rollback: set ``ordered_blocks: legacy_flattened`` and deploy
(the source viewer keeps reading the flattened document text).
``ordered_blocks_v1`` is rejected unless the reprocess job is marked complete.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from finsight.adapters.tracing._tracing_config import _ensure_standard_span_attributes
from finsight.core.config import load_config
from finsight.core.config.active_switches import collect_active_switch_values
from finsight.core.config.models import SwitchesConfig
from finsight.core.config.models.config import Config
from tests.unit.core.config.test_config_validation import _base_config, _make


@pytest.mark.switch
class TestOrderedBlocksSwitch:
    @pytest.mark.switch
    def test_ordered_blocks_v1_on(self) -> None:
        """The ordered_blocks_v1 path is accepted when reprocess is complete."""
        data = _base_config()
        data['switches']['ordered_blocks'] = 'ordered_blocks_v1'
        data['documents']['ordered_blocks_reprocess_complete'] = True
        config = _make(data)

        assert config.switches.ordered_blocks == 'ordered_blocks_v1'
        values = collect_active_switch_values(config)
        assert values['ordered_blocks'] == 'ordered_blocks_v1'
        assert values['order_source'] == 'ordered_blocks_v1'
        assert values['documents.ordered_blocks_reprocess_complete'] is True

    @pytest.mark.switch
    def test_ordered_blocks_v1_without_reprocess_fails_loudly(self) -> None:
        """ordered_blocks_v1 cannot be enabled before reprocess completes."""
        data = _base_config()
        data['switches']['ordered_blocks'] = 'ordered_blocks_v1'
        with pytest.raises(ValidationError, match='reprocess'):
            _make(data)

    @pytest.mark.switch
    def test_legacy_flattened_off(self) -> None:
        """The safe default path stays flattened and is published on traces."""
        switches = SwitchesConfig()
        assert switches.ordered_blocks == 'legacy_flattened'
        config = load_config('test')
        values = collect_active_switch_values(config)
        assert values['ordered_blocks'] == 'legacy_flattened'
        assert values['order_source'] == 'legacy_flattened'
        assert values['documents.ordered_blocks_reprocess_complete'] is False

    @pytest.mark.switch
    def test_rollback_to_legacy_flattened_off(self) -> None:
        """Rolling back is accepted even when reprocess was marked complete."""
        data = _base_config()
        data['switches']['ordered_blocks'] = 'legacy_flattened'
        data['documents']['ordered_blocks_reprocess_complete'] = True
        config = _make(data)
        assert config.switches.ordered_blocks == 'legacy_flattened'
        assert Config.model_validate(data).switches.ordered_blocks == 'legacy_flattened'

    @pytest.mark.switch
    def test_invalid_value_rejected_off(self) -> None:
        with pytest.raises(ValidationError):
            SwitchesConfig(ordered_blocks='unrecognized')  # type: ignore[arg-type]

    @pytest.mark.switch
    def test_trace_tags_carry_order_source(self) -> None:
        merged: dict = {}
        _ensure_standard_span_attributes(merged, 'ask', None, load_config('test'))
        assert merged['order_source'] == 'legacy_flattened'
        assert merged['active_switch_values']['ordered_blocks'] == 'legacy_flattened'
        assert merged['active_switch_values']['chunk_highlight'] == 'off'
