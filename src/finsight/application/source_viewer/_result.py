"""Map a finished source-view context onto ``SourceViewerResult``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ._step_helpers import _coalesce, _get_attr, _normalize_version_key, _text
from .models import SourceViewerResult

if TYPE_CHECKING:
    from .source_viewer_context import SourceViewerContext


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
    if lowered in {'draft'}:
        return 'draft'
    if lowered in {'final', 'committed', 'available', 'superseded', 'done'}:
        return 'final'
    return None


def _utf16_len(value: str) -> int:
    # Python len() counts code points; JS/contract offsets are UTF-16 code units.
    return len(value.encode('utf-16-le')) // 2


def _normalize_source_text(value: Any) -> str:
    text = _text(value)
    return text.replace('\r\n', '\n').replace('\r', '\n')


def _build_blocks(text: str) -> list[dict[str, Any]]:
    if not text:
        return []
    return [
        {
            'block_type': 'paragraph',
            'text': text,
            'start_char': 0,
            'end_char': _utf16_len(text),
        }
    ]


def _available_result(context: SourceViewerContext, initial: dict[str, Any]) -> SourceViewerResult:
    tables = context.tables if isinstance(context.tables, list) else list(context.tables or [])
    cited_id = _cited_version_id(context)
    readable_version = _version_number(context)
    locator = context.locator_token
    text = _normalize_source_text(context.text)
    blocks = _build_blocks(text)
    version_obj = context.version_obj
    doc_obj = context.document_obj
    page_number = _coalesce(context.page, initial['page'])
    page_count = _get_attr(version_obj, 'page_count', 'total_pages', 'page_total')
    sheet_name = _get_attr(context, 'sheet_name') or _get_attr(version_obj, 'sheet_name')
    category = _coalesce(_get_attr(doc_obj, 'category'), _get_attr(context, 'category'))
    period = _coalesce(_get_attr(doc_obj, 'period'), _get_attr(context, 'period'))
    doc_status = _normalize_doc_status(
        _coalesce(_get_attr(doc_obj, 'status'), _get_attr(context, 'document_status'))
    )
    highlight = context.highlight
    # Minimal v1 text highlight when locator provides offsets.
    if highlight is None and isinstance(context.locator_payload, dict):
        s = context.locator_payload.get('s')
        e = context.locator_payload.get('e')
        if s is not None and e is not None:
            highlight = {
                'highlight_type': 'text',
                'start_char': int(s),
                'end_char': int(e),
                'table_id': None,
                'row_index': None,
                'col_index': None,
                'region': None,
            }
    return SourceViewerResult(
        schema_version=1,
        status='available',
        document_id=_coalesce(context.document_id, initial['document_id']),
        document_title=context.document_title,
        document_version=_coalesce(initial['version_id'], cited_id),
        version_number=readable_version,
        page_number=page_number,
        page_count=page_count,
        sheet_name=sheet_name,
        category=category,
        period=period,
        document_status=doc_status,
        needs_review=bool(context.needs_review),
        newer_version_available=bool(context.newer_available),
        newer_version_id=context.newer_id,
        original_available=bool(context.original_available),
        citation_locator=locator,
        blocks=blocks,
        tables=tables,
        highlight=highlight,
        outcome='success',
        result='available',
        original_link=_coalesce(context.signed_original_link, _get_attr(context, 'original_link')),
        trace_id=context.trace_id,
        company_id=_coalesce(context.company_id, initial['company_id']),
        user_id=context.user_id,
        role=context.role,
    )


def _stopped_result(
    context: SourceViewerContext, outcome: str, initial: dict[str, Any]
) -> SourceViewerResult:
    locator = context.locator_token
    return SourceViewerResult(
        schema_version=1,
        status='not_available',
        document_id=_coalesce(context.document_id, initial['document_id']),
        document_title=None,
        document_version=_coalesce(initial.get('version_id'), _get_attr(context, 'version_id')),
        version_number=_version_number(context),
        page_number=_coalesce(context.page, initial.get('page')),
        page_count=None,
        sheet_name=None,
        category=None,
        period=None,
        document_status=None,
        needs_review=False,
        newer_version_available=False,
        newer_version_id=None,
        original_available=False,
        citation_locator=locator,
        blocks=[],
        tables=[],
        highlight=None,
        outcome='error' if outcome == 'error' else 'not_available',
        result='not_available',
        original_link=None,
        trace_id=context.trace_id,
        company_id=_coalesce(context.company_id, initial['company_id']),
        user_id=context.user_id,
        role=context.role,
    )


def build_source_viewer_result(
    context: SourceViewerContext, outcome: str, initial: dict[str, Any]
) -> SourceViewerResult:
    """Build the result value object and record it on the context."""
    if outcome == 'success':
        result = _available_result(context, initial)
    else:
        result = _stopped_result(context, outcome, initial)
    context.outcome = outcome
    context.result_obj = result
    return result


__all__ = ['build_source_viewer_result']
