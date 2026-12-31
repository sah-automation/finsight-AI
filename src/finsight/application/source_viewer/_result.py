"""Map a finished source-view context onto ``SourceViewerResult``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ._step_helpers import _as_int, _coalesce, _get_attr, _normalize_version_key, _text
from ._v1_build import build_v1_content
from .models import SourceViewerResult

if TYPE_CHECKING:
    from .source_viewer_context import SourceViewerContext


def _id_str(value: Any) -> str | None:
    """Contract identity fields are strings; DB entities may carry ``uuid.UUID``.

    Real repository rows decode uuid columns to ``uuid.UUID`` objects. The v1
    response contract requires ``str``, and an uncoerced value here collapses
    every citation to a non-leaking 404 at serialization time.
    """
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _cited_version_id(context: SourceViewerContext) -> Any:
    version_obj = context.version_obj
    if version_obj is None:
        return None
    try:
        return _normalize_version_key(version_obj)
    except Exception:  # noqa: BLE001
        return None


def _version_number(context: SourceViewerContext) -> Any:
    """Human-readable version number, kept separate from the UUID version id."""
    version_obj = context.version_obj
    if version_obj is None:
        return None
    return _get_attr(version_obj, 'version', 'version_number', 'revision')


def _normalize_doc_status(value: Any) -> str | None:
    if value is None:
        return None
    lowered = str(getattr(value, 'value', value)).strip().lower()
    if lowered == 'draft':
        return 'draft'
    if lowered in {'final', 'committed', 'available', 'superseded', 'done'}:
        return 'final'
    return None


def _page_fields(
    context: SourceViewerContext, initial: dict[str, Any]
) -> tuple[int | None, int | None]:
    page = _as_int(_coalesce(context.page, initial.get('page')))
    version_obj = context.version_obj
    page_count = _as_int(_get_attr(version_obj, 'page_count', 'total_pages', 'page_total'))
    if page is not None and page_count is not None and not 1 <= page <= page_count:
        page_count = None
    return page, page_count


def _review_fields(context: SourceViewerContext, tables: list[dict[str, Any]]) -> tuple[bool, Any]:
    needs_review = bool(context.needs_review) or any(t['needs_review'] for t in tables)
    reason = next(
        (
            t['needs_review_reason']
            for t in tables
            if t['needs_review'] and t.get('needs_review_reason')
        ),
        None,
    )
    return needs_review, reason


def _available_result(context: SourceViewerContext, initial: dict[str, Any]) -> SourceViewerResult:
    page_number, page_count = _page_fields(context, initial)
    max_rows = _as_int(_get_attr(context, 'max_table_rows'))
    if max_rows is None:
        raise ValueError('max_table_rows must be supplied from config')
    review_policy = _get_attr(context, 'review_policy')
    if review_policy is None:
        raise ValueError('review_policy must be supplied from config')
    blocks, tables, highlight, highlights = build_v1_content(
        context,
        max_rows=max_rows,
        review_policy=review_policy,
        page_number=page_number,
        page_count=page_count,
    )
    doc_obj = context.document_obj
    version_obj = context.version_obj
    doc_status = _normalize_doc_status(
        _coalesce(_get_attr(doc_obj, 'status'), _get_attr(context, 'document_status'))
    )
    needs_review, reason = _review_fields(context, tables)
    return SourceViewerResult(
        schema_version=1,
        status='available',
        document_id=_id_str(_coalesce(context.document_id, initial.get('document_id'))),
        document_title=context.document_title,
        document_version=_id_str(_coalesce(initial.get('version_id'), _cited_version_id(context))),
        version_number=_as_int(_version_number(context)),
        page_number=page_number,
        page_count=page_count,
        sheet_name=_text(_get_attr(context, 'sheet_name') or _get_attr(version_obj, 'sheet_name'))
        or None,
        category=_coalesce(_get_attr(doc_obj, 'category'), _get_attr(context, 'category')),
        period=_coalesce(_get_attr(doc_obj, 'period'), _get_attr(context, 'period')),
        document_status=doc_status,
        needs_review=needs_review,
        needs_review_reason=reason,
        newer_version_available=bool(context.newer_available),
        newer_version_id=context.newer_id,
        original_available=bool(context.original_available),
        citation_locator=context.locator_token,
        blocks=blocks,
        tables=tables,
        highlight=highlight,
        highlights=highlights,
        outcome='success',
        result='available',
        original_link=_coalesce(context.signed_original_link, _get_attr(context, 'original_link')),
        original_link_expires_at=context.original_link_expires_at,
        trace_id=context.trace_id,
        company_id=_coalesce(context.company_id, initial.get('company_id')),
        user_id=context.user_id,
        role=context.role,
    )


def _stopped_result(
    context: SourceViewerContext, outcome: str, initial: dict[str, Any]
) -> SourceViewerResult:
    return SourceViewerResult(
        schema_version=1,
        status='not_available',
        document_id=_id_str(_coalesce(context.document_id, initial.get('document_id'))),
        document_version=_id_str(
            _coalesce(initial.get('version_id'), _get_attr(context, 'version_id'))
        ),
        citation_locator=context.locator_token,
        outcome=outcome,
        result='not_available',
        error_kind=context.error_kind,
        trace_id=context.trace_id,
        company_id=_coalesce(context.company_id, initial.get('company_id')),
        user_id=context.user_id,
        role=context.role,
    )


def build_source_viewer_result(
    context: SourceViewerContext, outcome: str, initial: dict[str, Any]
) -> SourceViewerResult:
    """Build the result value object and record it on the context."""
    result = (
        _available_result(context, initial)
        if outcome == 'success'
        else _stopped_result(context, outcome, initial)
    )
    context.outcome = outcome
    context.result_obj = result
    return result


__all__ = ['build_source_viewer_result']
