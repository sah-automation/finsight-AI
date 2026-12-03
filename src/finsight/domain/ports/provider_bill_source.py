"""Port for reading the provider bill already delivered to storage."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from decimal import Decimal


class ProviderBillSource(ABC):
    """Read-only source of real provider-billed totals, scoped by company."""

    @abstractmethod
    async def get_billed_total_usd(
        self, company_id: object, year: int, month: int
    ) -> Decimal | None:
        """Return the billed total, or None when no bill exists for the month."""
