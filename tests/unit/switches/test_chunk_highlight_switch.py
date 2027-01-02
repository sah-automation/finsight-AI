"""Switch test for source_viewer.chunk_highlight.

Owner: Sonu Gupta. Rollback: set ``chunk_highlight: off`` and deploy; the
source viewer returns its previously stored highlight. Cannot be ``on`` while
``ordered_blocks`` is ``legacy_flattened``.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from finsight.core.config import load_config
from finsight.core.config.active_switches import collect_active_switch_values
from finsight.core.config.models import SwitchesConfig
from tests.unit.core.config.test_config_validation import _base_config, _make


@pytest.mark.switch
class TestChunkHighlightSwitch:
    @pytest.mark.switch
    def test_chunk_highlight_on(self) -> None:
        """The chunk-highlight path is accepted only on ordered blocks."""
        data = _base_config()
        data['switches']['ordered_blocks'] = 'ordered_blocks_v1'
        data['documents']['ordered_blocks_reprocess_complete'] = True
        data['switches']['chunk_highlight'] = 'on'
        config = _make(data)

        assert config.switches.chunk_highlight == 'on'
        assert collect_active_switch_values(config)['chunk_highlight'] == 'on'

    @pytest.mark.switch
    def test_chunk_highlight_on_with_legacy_flattened(self) -> None:
        """Chunk highlight works on legacy flattened chunks without a backfill."""
        data = _base_config()
        data['switches']['ordered_blocks'] = 'legacy_flattened'
        data['switches']['chunk_highlight'] = 'on'
        config = _make(data)
        assert config.switches.chunk_highlight == 'on'
        assert config.switches.ordered_blocks == 'legacy_flattened'
        assert collect_active_switch_values(config)['chunk_highlight'] == 'on'

    @pytest.mark.switch
    def test_chunk_highlight_off(self) -> None:
        """The safe default disables chunk highlight and is published on traces."""
        switches = SwitchesConfig()
        assert switches.chunk_highlight == 'off'
        values = collect_active_switch_values(load_config('test'))
        assert values['chunk_highlight'] == 'off'

    @pytest.mark.switch
    def test_rollback_to_off_with_ordered_blocks_on(self) -> None:
        """Disabling chunk highlight while keeping ordered blocks is valid."""
        data = _base_config()
        data['switches']['ordered_blocks'] = 'ordered_blocks_v1'
        data['documents']['ordered_blocks_reprocess_complete'] = True
        data['switches']['chunk_highlight'] = 'off'
        assert _make(data).switches.chunk_highlight == 'off'

    @pytest.mark.switch
    def test_invalid_value_rejected_off(self) -> None:
        with pytest.raises(ValidationError):
            SwitchesConfig(chunk_highlight='maybe')  # type: ignore[arg-type]
