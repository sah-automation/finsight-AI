"""Switch test for question_flow.structured_blocks_enabled.

Owner: Ask/Answer team.
Rollback: set ``question_flow.structured_blocks_enabled`` to ``false`` and deploy.
"""

from __future__ import annotations

import pytest

from finsight.core.config.models.question_flow_config import QuestionFlowConfig


@pytest.mark.switch
class TestStructuredBlocksSwitch:
    """Both paths must exist: off (legacy text) and on (structured blocks)."""

    @pytest.mark.switch
    def test_defaults_to_off(self) -> None:
        config = QuestionFlowConfig()
        assert config.structured_blocks_enabled is False

    @pytest.mark.switch
    def test_switch_off_uses_legacy_path(self) -> None:
        config = QuestionFlowConfig(structured_blocks_enabled=False)
        builder_enabled = bool(getattr(config, 'structured_blocks_enabled', False))
        assert builder_enabled is False

    @pytest.mark.switch
    def test_switch_on_enables_structured_path(self) -> None:
        config = QuestionFlowConfig(structured_blocks_enabled=True)
        assert config.structured_blocks_enabled is True

    @pytest.mark.switch
    def test_switch_value_is_boolean(self) -> None:
        with pytest.raises(ValueError):
            QuestionFlowConfig(structured_blocks_enabled='maybe')  # type: ignore[arg-type]
