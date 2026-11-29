"""Provider-bill reconciliation value object."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from decimal import Decimal


@dataclass(frozen=True, slots=True)
class ReconciliationStatus:
    """Measured gap between estimated spend and the real provider bill."""

    estimated_total_usd: Decimal
    provider_billed_usd: Decimal | None
    gap_percent: float | None
    tolerance_percent: int | None
    within_tolerance: bool

    @classmethod
    def no_bill(
        cls, estimated_total_usd: Decimal, tolerance_percent: int | None
    ) -> ReconciliationStatus:
        """Report an absent bill without inventing a gap."""
        return cls(
            estimated_total_usd=estimated_total_usd,
            provider_billed_usd=None,
            gap_percent=None,
            tolerance_percent=tolerance_percent,
            within_tolerance=False,
        )
