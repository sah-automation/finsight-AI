"""Read-only derivations from metering usage rows."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from finsight.domain.value_objects.reconciliation_status import ReconciliationStatus

from ._metering_helpers import _text

_LLM_SERVICE = 'llm'
_EXTRACTION_SERVICE = 'extraction'
_COST_PRECISION = Decimal('0.001')
_PERCENT_PRECISION = Decimal('0.1')


def _record_cost(record: dict[str, Any]) -> Decimal:
    return Decimal(str(record.get('cost') or record.get('estimated_cost') or '0'))


def derive_usage_figures(records: list[dict[str, Any]]) -> tuple[int, int, Decimal | None]:
    """Count answered Questions by Trace and processed Documents by extraction row."""
    llm_cost = Decimal('0')
    traces: set[str] = set()
    documents = 0

    for record in records:
        service = _text(record.get('service'))
        if service == _LLM_SERVICE:
            llm_cost += _record_cost(record)
            trace = _text(record.get('trace_id'))
            if trace:
                traces.add(trace)
        elif service == _EXTRACTION_SERVICE:
            documents += 1

    questions = len(traces)
    cost_per_question = None
    if questions:
        cost_per_question = (llm_cost / questions).quantize(_COST_PRECISION, rounding=ROUND_HALF_UP)

    return questions, documents, cost_per_question


def build_reconciliation(
    estimated_total: Decimal, provider_billed: Decimal | None, tolerance_percent: int | None
) -> ReconciliationStatus:
    """Measure the gap against the real bill, or report an absent bill."""
    if provider_billed is None:
        return ReconciliationStatus.no_bill(estimated_total, tolerance_percent)

    if provider_billed <= 0:
        # A zero bill is present but has no denominator for a gap.
        return ReconciliationStatus(
            estimated_total_usd=estimated_total,
            provider_billed_usd=provider_billed,
            gap_percent=None,
            tolerance_percent=tolerance_percent,
            within_tolerance=False,
        )

    gap = abs(estimated_total - provider_billed) / provider_billed * Decimal('100')
    within_tolerance = tolerance_percent is not None and gap <= tolerance_percent
    gap_percent = float(gap.quantize(_PERCENT_PRECISION, rounding=ROUND_HALF_UP))
    return ReconciliationStatus(
        estimated_total_usd=estimated_total,
        provider_billed_usd=provider_billed,
        gap_percent=gap_percent,
        tolerance_percent=tolerance_percent,
        within_tolerance=within_tolerance,
    )
