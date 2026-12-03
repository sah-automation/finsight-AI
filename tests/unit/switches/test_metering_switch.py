"""Switch test for usage_metering_enabled."""

from __future__ import annotations

import pytest

from finsight.adapters.metering.dynamo_metering import DynamoMetering
from finsight.adapters.metering.dynamo_metering_read import DynamoMeteringRead
from finsight.core.config.models import SwitchesConfig


@pytest.mark.switch
class TestMeteringSwitch:
    """Tests for usage_metering_enabled switch."""

    @pytest.mark.switch
    def test_metering_on(self) -> None:
        """Test behavior when switch is ENABLED."""
        switches = SwitchesConfig(usage_metering_enabled=True)
        metering = DynamoMetering(config={'switches': switches})
        assert metering.metering_enabled is True

    @pytest.mark.switch
    def test_metering_off(self) -> None:
        """Test behavior when switch is DISABLED."""
        switches = SwitchesConfig(usage_metering_enabled=False)
        metering = DynamoMetering(config={'switches': switches})
        assert metering.metering_enabled is False

    @pytest.mark.switch
    def test_metering_read_on(self) -> None:
        """Test read adapter behavior when switch is ENABLED."""
        switches = SwitchesConfig(usage_metering_enabled=True)
        metering_read = DynamoMeteringRead(config={'switches': switches})
        assert metering_read.enabled is True
        assert metering_read.metering_enabled is True

    @pytest.mark.switch
    def test_metering_read_off(self) -> None:
        """Test read adapter behavior when switch is DISABLED."""
        switches = SwitchesConfig(usage_metering_enabled=False)
        metering_read = DynamoMeteringRead(config={'switches': switches})
        assert metering_read.enabled is False
        assert metering_read.metering_enabled is False
