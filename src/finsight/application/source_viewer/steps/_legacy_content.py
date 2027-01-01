"""Legacy content fetching (chunks and tables) for source viewer."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from finsight.application.source_viewer._step_helpers import (
    _as_list,
    _await,
    _call_chunk_get,
    _call_chunk_list,
    _call_table_get,
    _call_table_list,
    _coalesce,
    _get_attr,
    _text,
)
from finsight.application.source_viewer.step_result import StepResult
from finsight.application.source_viewer.steps._ordered_blocks import (
    _RunParams,
    _table_text,
    _table_to_payload,
)

logger = logging.getLogger(__name__)


@dataclass
class _LegacyContentDeps:
    chunk_repo: Any
    table_repo: Any
    max_table_rows: int | None
    review_policy: Any


async def _list_raw_tables(
    table_repo: Any,
    company_id: Any,
    version_id: Any,
    document_id: Any,
    page: Any,
) -> list[Any]:
    if table_repo is None:
        return []
    rows = await _call_table_list(table_repo, company_id, version_id, document_id, page)
    return _as_list(rows)


def _filter_rows_by_page(rows: list[Any], page: Any) -> list[Any]:
    if page is None:
        return rows
    filtered = []
    for row in rows:
        row_page = _get_attr(row, 'page', 'page_number')
        if row_page is not None and int(row_page) != int(page):
            continue
        filtered.append(row)
    return filtered


def _apply_table_payloads(context: Any, tables_list: list[Any]) -> None:
    context.table_payload = tables_list[0] if tables_list else None
    context.tables = tables_list


def _set_chunk_context(params: _RunParams, chunk_obj: Any) -> None:
    params.context.chunk_obj = chunk_obj
    params.context.text = _text(_get_attr(chunk_obj, 'text'))
    params.context.needs_review = bool(_get_attr(chunk_obj, 'needs_review'))
    params.context.content_type = 'text'


def _set_table_context(params: _RunParams, matched: Any, payload: Any) -> None:
    text = _coalesce(_get_attr(matched, 'text'), '') or _table_text(payload)
    params.context.chunk_obj = None
    params.context.text = text if text is not None else ''
    params.context.needs_review = bool(_get_attr(matched, 'needs_review'))
    params.context.content_type = 'table'
    params.context.table_payload = payload
    params.context.tables = [payload] if payload else []


def _set_aggregate_context(
    params: _RunParams,
    text: str,
    needs_review: bool,
    content_type: str,
    table_payload: Any,
) -> None:
    params.context.chunk_obj = None
    params.context.text = text
    params.context.needs_review = needs_review
    params.context.content_type = content_type
    params.context.table_payload = table_payload
    params.context.tables = [table_payload] if table_payload else []


async def _fetch_chunk(params: _RunParams, deps: _LegacyContentDeps) -> Any:
    repo = deps.chunk_repo
    if repo is None:
        return None
    return await _await(_call_chunk_get(repo, params.company_id, params.supplied))


async def _fetch_tables(params: _RunParams, deps: _LegacyContentDeps) -> list[Any]:
    rows = await _list_raw_tables(
        deps.table_repo,
        params.company_id,
        params.version_id,
        params.document_id,
        params.page,
    )
    return _filter_rows_by_page(rows, params.page)


async def run_chunk(
    params: _RunParams,
    deps: _LegacyContentDeps,
) -> StepResult:
    chunk_obj = await _fetch_chunk(params, deps)
    if chunk_obj is None:
        return StepResult.stop_with_not_available(params.context)
    c_version = _get_attr(chunk_obj, 'version_id', 'version')
    if (
        c_version is not None
        and params.version_id is not None
        and str(c_version) != str(params.version_id)
    ):
        return StepResult.stop_with_not_available(params.context)
    c_page = _get_attr(chunk_obj, 'page_number', 'page')
    if params.page is not None and c_page is not None and int(c_page) != int(params.page):
        return StepResult.stop_with_not_available(params.context)
    _set_chunk_context(params, chunk_obj)
    tables_rows = await _fetch_tables(params, deps)
    tables_list = []
    for row in tables_rows:
        payload = _table_to_payload(row)
        if payload is not None:
            tables_list.append(payload)
    _apply_table_payloads(params.context, tables_list)
    return StepResult.continue_(params.context)


async def _find_matching_table(params: _RunParams, deps: _LegacyContentDeps) -> Any:
    rows = await _list_raw_tables(
        deps.table_repo,
        params.company_id,
        params.version_id,
        params.document_id,
        params.page,
    )
    for row in rows:
        if str(_get_attr(row, 'table_id', 'id', 'table')) == str(params.supplied):
            return row
    repo = deps.table_repo
    if repo is not None:
        try:
            return await _await(
                _call_table_get(
                    repo,
                    params.company_id,
                    params.supplied,
                    params.version_id,
                    params.document_id,
                    params.page,
                )
            )
        except Exception as exc:  # noqa: BLE001 - best-effort table get, ignore all errors
            logger.debug('Table get failed (best-effort): %s', exc)
    return None


async def run_table(
    params: _RunParams,
    deps: _LegacyContentDeps,
) -> StepResult:
    matched = await _find_matching_table(params, deps)
    if matched is None:
        return StepResult.stop_with_not_available(params.context)
    payload = _table_to_payload(matched)
    _set_table_context(params, matched, payload)
    return StepResult.continue_(params.context)


async def _fetch_chunks(params: _RunParams, deps: _LegacyContentDeps) -> list[Any]:
    chunk_repo = deps.chunk_repo
    if chunk_repo is None:
        return []
    chunks = await _call_chunk_list(
        chunk_repo, params.company_id, params.version_id, params.document_id, params.page
    )
    return _as_list(chunks)


async def _fetch_aggregate_tables(params: _RunParams, deps: _LegacyContentDeps) -> list[Any]:
    rows = await _list_raw_tables(
        deps.table_repo,
        params.company_id,
        params.version_id,
        params.document_id,
        params.page,
    )
    return _filter_rows_by_page(rows, params.page)


def _determine_content_type(text: str, t_type: Any, tables_list: list[Any]) -> str:
    if tables_list:
        return 'table' if text.strip() == '' or str(t_type or '').lower() == 'table' else 'text'
    return 'text'


async def run_aggregate(
    params: _RunParams,
    deps: _LegacyContentDeps,
) -> StepResult:
    t_type = _get_attr(params.context, 't_type', 'type', 'content_type_hint')
    if t_type is None:
        locator_payload = params.context.locator_payload
        if isinstance(locator_payload, dict):
            t_type = locator_payload.get('t')
    chunks = await _fetch_chunks(params, deps)
    filtered = [row for row in chunks if _get_attr(row, 'is_active') is not False]
    filtered = _filter_rows_by_page(filtered, params.page)
    text = '\n'.join(
        _text(_get_attr(row, 'text')) for row in filtered if _get_attr(row, 'text') is not None
    )
    needs_review = any(bool(_get_attr(row, 'needs_review')) for row in filtered)
    tables_rows = await _fetch_aggregate_tables(params, deps)
    tables_list = []
    for row in tables_rows:
        payload = _table_to_payload(row)
        if payload is not None:
            tables_list.append(payload)
    table_payload = tables_list[0] if tables_list else None
    content_type = _determine_content_type(text, t_type, tables_list)
    _set_aggregate_context(params, text, needs_review, content_type, table_payload)
    return StepResult.continue_(params.context)


__all__ = ['_LegacyContentDeps', 'run_aggregate', 'run_chunk', 'run_table']
