"""Structured answer block validation for the output gate (issue #561).

All checks are pure: citations, numbers and PII are verified against the
context prepared by the application layer. Any failing block fails the answer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from finsight.domain.services.input_gate import detect_pii

from ._output_gate_math import _extract_numbers, _to_decimal
from .output_verification_result import OutputVerificationResult

if TYPE_CHECKING:
    from decimal import Decimal

_VALID_STATUSES = frozenset({'computed', 'estimated', 'needs_review'})


def _empty_result(mode: str) -> OutputVerificationResult:
    """Neutral result for an answer with no blocks."""
    return OutputVerificationResult(
        passed=True,
        citation_ok=True,
        numbers_ok=True,
        pii_ok=True,
        citation_present=False,
        numbers=[],
        allowed_numbers=[],
        mismatched_numbers=[],
        pii_kinds=[],
        mode=mode,
        reasons=[],
        reason=None,
    )


def _valid_citations(citations: Any) -> bool:
    """Presence check with optional evidence validation."""
    ok = len(citations) > 0
    try:
        from finsight.domain.services.evidence_checker import is_citation_valid

        if citations:
            ok = all(is_citation_valid(c) for c in citations)
    except Exception:
        pass
    return ok


def _check_numbers(numbers: list[Decimal], allowed: set[Decimal]) -> tuple[bool, list[Decimal]]:
    """Return whether every number is grounded and the ungrounded subset."""
    mismatched = [num for num in numbers if num not in allowed]
    return (not mismatched), mismatched


def _pii_kinds(gate: Any, text: str) -> list[str]:
    return detect_pii(text) if gate.pii_detection_enabled else []


def _highlighted_row_ok(value: object, row_count: int) -> bool:
    if value is None:
        return True
    try:
        return 0 <= int(cast('int | str', value)) < row_count
    except (TypeError, ValueError):
        return False


def _chart_numbers(series: list[Any], variance_rows: list[Any]) -> list[Decimal]:
    """Extract every numeric value from series points and variance rows."""
    numbers: list[Decimal] = []
    for dataset in series:
        for point in dataset.get('points', []):
            value = point.get('value')
            if value is not None:
                dec = _to_decimal(value)
                if dec is not None:
                    numbers.append(dec)
    for row in variance_rows:
        for key in ('actual', 'budget', 'variance'):
            value = row.get(key)
            if value is not None:
                dec = _to_decimal(value)
                if dec is not None:
                    numbers.append(dec)
    return numbers


def _statuses_ok(series: list[Any]) -> bool:
    """Every chart point must carry a recognised computation status."""
    return all(
        point.get('computation_status') in _VALID_STATUSES
        for dataset in series
        for point in dataset.get('points', [])
    )


def _check_text(gate: Any, block: Any, allowed: set[Decimal]) -> OutputVerificationResult:
    """Validate a TextBlock with the same checks as text-only answers."""
    return cast(
        'OutputVerificationResult',
        gate._check_impl(
            text=getattr(block, 'text', ''),
            citations=getattr(block, 'citations', []),
            allowed_numbers=list(allowed),
        ),
    )


def _check_table(gate: Any, block: Any, allowed: set[Decimal]) -> OutputVerificationResult:
    """Validate every table cell against cited source numbers."""
    citations = getattr(block, 'citations', [])
    rows = getattr(block, 'rows', [])
    headers = getattr(block, 'headers', [])
    numbers = [num for row in rows for cell in row for num in _extract_numbers(str(cell))]
    numbers_ok, mismatched = _check_numbers(numbers, allowed)
    citation_ok = _valid_citations(citations)
    row_ok = _highlighted_row_ok(getattr(block, 'highlighted_row', None), len(rows))
    pii = _pii_kinds(gate, ' '.join(headers) + ' ' + ' '.join(str(c) for row in rows for c in row))
    reasons: list[str] = []
    if not citation_ok:
        reasons.append('table_missing_citation' if not citations else 'table_invalid_citation')
    if not numbers_ok:
        reasons.append('table_number_mismatch')
    if not row_ok:
        reasons.append('table_highlighted_row_out_of_range')
    if pii:
        reasons.append('table_pii_detected')
    passed = citation_ok and numbers_ok and row_ok and not pii
    return OutputVerificationResult(
        passed,
        citation_ok=citation_ok,
        numbers_ok=numbers_ok and row_ok,
        pii_ok=not pii,
        citation_present=bool(citations),
        numbers=sorted(numbers, key=str),
        allowed_numbers=sorted(allowed, key=str),
        mismatched_numbers=mismatched,
        pii_kinds=pii,
        mode=gate.mode,
        reasons=reasons,
        reason=reasons[0] if reasons else None,
    )


def _check_chart(gate: Any, block: Any, allowed: set[Decimal]) -> OutputVerificationResult:
    """Validate chart series, variance rows and point computation statuses."""
    citations = getattr(block, 'citations', [])
    series = getattr(block, 'series', [])
    numbers = _chart_numbers(series, getattr(block, 'variance_rows', []))
    numbers_ok, mismatched = _check_numbers(numbers, allowed)
    citation_ok = _valid_citations(citations) and _statuses_ok(series)
    pii = _pii_kinds(gate, ' '.join(ds.get('label', '') for ds in series))
    reasons: list[str] = []
    if not citation_ok:
        reasons.append(
            'chart_missing_citation' if not citations else 'chart_invalid_citation_or_status'
        )
    if not numbers_ok:
        reasons.append('chart_number_mismatch')
    if pii:
        reasons.append('chart_pii_detected')
    passed = citation_ok and numbers_ok and not pii
    return OutputVerificationResult(
        passed,
        citation_ok=citation_ok,
        numbers_ok=numbers_ok,
        pii_ok=not pii,
        citation_present=bool(citations),
        numbers=sorted(numbers, key=str),
        allowed_numbers=sorted(allowed, key=str),
        mismatched_numbers=mismatched,
        pii_kinds=pii,
        mode=gate.mode,
        reasons=reasons,
        reason=reasons[0] if reasons else None,
    )


def _validate_block(block: Any, allowed: set[Decimal], gate: Any) -> OutputVerificationResult:
    """Dispatch a block to its type-specific validator."""
    block_type = getattr(block, 'block_type', None)
    if block_type == 'table':
        return _check_table(gate, block, allowed)
    if block_type == 'chart':
        return _check_chart(gate, block, allowed)
    return _check_text(gate, block, allowed)


def _combine_results(
    results: list[OutputVerificationResult], allowed: set[Decimal], mode: str
) -> OutputVerificationResult:
    """Fold per-block results into one all-or-nothing verdict."""
    reasons = [reason for result in results for reason in result.reasons]
    return OutputVerificationResult(
        all(result.citation_ok for result in results),
        citation_ok=all(result.citation_ok for result in results),
        numbers_ok=all(result.numbers_ok for result in results),
        pii_ok=all(result.pii_ok for result in results),
        citation_present=any(result.citation_present for result in results),
        numbers=sorted((num for r in results for num in r.numbers), key=str),
        allowed_numbers=sorted(
            allowed | {num for r in results for num in r.allowed_numbers}, key=str
        ),
        mismatched_numbers=[num for r in results for num in r.mismatched_numbers],
        pii_kinds=[kind for r in results for kind in r.pii_kinds],
        mode=mode,
        reasons=reasons,
        reason=reasons[0] if reasons else None,
    )


def check_blocks(
    gate: Any,
    blocks: list[Any],
    *,
    calculated_results: object = None,
    cited_chunk_numbers: object = None,
    extra_numbers: object = None,
) -> OutputVerificationResult:
    """Validate all blocks; any failing block fails the whole answer."""
    if not blocks:
        return _empty_result(gate.mode)
    allowed = gate._allowed_numbers(calculated_results, cited_chunk_numbers, extra_numbers)
    results = [_validate_block(block, allowed, gate) for block in blocks]
    return _combine_results(results, allowed, gate.mode)
