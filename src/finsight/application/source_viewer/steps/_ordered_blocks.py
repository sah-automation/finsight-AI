"""Ordered blocks content fetching for source viewer (Group 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from finsight.application.source_viewer.source_viewer_context import SourceViewerContext
    from finsight.application.source_viewer.step_result import StepResult

from finsight.application.source_viewer._step_helpers import (
    _await,
    _call_table_get,
    _get_attr,
)
from finsight.application.source_viewer.context_window import (
    ContextWindow,
    ContextWindowConfig,
    calculate_context_window,
)


@dataclass
class _RunParams:
    context: Any
    company_id: Any
    version_id: Any
    document_id: Any
    page: Any
    supplied: Any


@dataclass
class _WindowContentParams:
    repo: Any
    company_id: Any
    version_id: Any
    document_id: Any
    page: Any
    all_blocks: list[Any]
    cited_id: str
    content_type: str
    table_row: int | None
    config: ContextWindowConfig


async def _parse_locator(locator_payload: Any) -> tuple[str | None, str | None, int | None]:
    cited_chunk_id = None
    cited_table_id = None
    table_row = None
    if isinstance(locator_payload, dict):
        t = locator_payload.get('t')
        if t == 'chunk_span':
            cited_chunk_id = locator_payload.get('c')
        elif t == 'table':
            cited_table_id = locator_payload.get('c')
            table_row = locator_payload.get('ri')
        elif t == 'chunk':
            cited_chunk_id = locator_payload.get('c')
        elif t == 'table':
            cited_table_id = locator_payload.get('c')
    return cited_chunk_id, cited_table_id, table_row


def _determine_content_type(context: SourceViewerContext) -> str:
    category = _get_attr(context, 'category')
    if category == 'pdf' or _get_attr(context.document_obj, 'category') == 'pdf':
        return 'pdf'
    if category in {'docx', 'word'} or _get_attr(context.document_obj, 'category') in {
        'docx',
        'word',
    }:
        return 'word'
    return 'text'


async def _fetch_all_blocks(repo: Any, company_id: Any, version_id: Any) -> list[Any]:
    blocks = await repo.list_version_blocks(company_id, version_id)
    return blocks if blocks else []


async def _build_window_content(
    params: _WindowContentParams,
    table_repo: Any,
) -> tuple[str, list[Any], list[Any], ContextWindow]:
    window = calculate_context_window(
        params.all_blocks,
        params.cited_id,
        params.config,
        content_type=params.content_type,
        table_row=params.table_row,
    )
    window_blocks = await params.repo.list_window(
        params.company_id, params.version_id, window.first_order, window.last_order
    )
    text_parts = []
    tables_list: list[Any] = []
    for block in window_blocks:
        if block.block_type in {'paragraph', 'heading'}:
            if block.text:
                text_parts.append(block.text)
        elif block.block_type == 'table':
            table_obj = await _await(
                _call_table_get(
                    table_repo,
                    params.company_id,
                    block.table_id,
                    params.version_id,
                    params.document_id,
                    params.page,
                )
            )
            if table_obj:
                payload = _table_to_payload(table_obj)
                if payload:
                    tables_list.append(payload)
    text = '\n'.join(text_parts)
    return text, tables_list, window_blocks, window


async def _validate_ordered_blocks_repo(
    ordered_block_repo: Any,
    params: _RunParams,
    step_result_factory: type[StepResult],
) -> bool:
    if ordered_block_repo is None:
        return False
    total_blocks: int = await ordered_block_repo.count_version_blocks(
        params.company_id, params.version_id
    )
    return total_blocks > 0


async def _fetch_and_validate_blocks(
    ordered_block_repo: Any,
    params: _RunParams,
    step_result_factory: type[StepResult],
) -> list[Any] | None:
    all_blocks = await _fetch_all_blocks(ordered_block_repo, params.company_id, params.version_id)
    if not all_blocks:
        return None
    return all_blocks


def _apply_ordered_blocks_context(
    ctx: Any,
    text: str,
    tables_list: list[Any],
    window_blocks: list[Any],
    window: ContextWindow,
) -> None:
    ctx.chunk_obj = None
    ctx.text = text
    ctx.needs_review = any(b.needs_review for b in window_blocks if b.block_type != 'table')
    ctx.content_type = 'text'
    ctx.table_payload = tables_list[0] if tables_list else None
    ctx.tables = tables_list
    ctx.ordered_blocks = window_blocks
    ctx.context_window = window


@dataclass
class _WindowParamsBuilder:
    params: _RunParams
    repo: Any
    all_blocks: list[Any]
    cited_id: str
    content_type: str
    table_row: int | None
    config: ContextWindowConfig

    def build(self) -> _WindowContentParams:
        return _WindowContentParams(
            repo=cast('Any', self.repo),
            company_id=self.params.company_id,
            version_id=self.params.version_id,
            document_id=self.params.document_id,
            page=self.params.page,
            all_blocks=self.all_blocks,
            cited_id=self.cited_id,
            content_type=self.content_type,
            table_row=self.table_row,
            config=self.config,
        )


def _build_window_params(builder: _WindowParamsBuilder) -> _WindowContentParams:
    return builder.build()


async def _fetch_window_content(
    ordered_block_repo: Any,
    table_repo: Any,
    params: _RunParams,
    config: ContextWindowConfig,
    step_result_factory: type[StepResult],
) -> tuple[str, list[Any], list[Any], ContextWindow] | None:
    if not await _validate_ordered_blocks_repo(ordered_block_repo, params, step_result_factory):
        return None
    all_blocks = await _fetch_and_validate_blocks(ordered_block_repo, params, step_result_factory)
    if all_blocks is None:
        return None
    cited_chunk_id, cited_table_id, table_row = await _parse_locator(params.context.locator_payload)
    content_type = _determine_content_type(params.context)
    cited_id = cited_chunk_id or cited_table_id or str(params.supplied)
    builder = _WindowParamsBuilder(
        params, ordered_block_repo, all_blocks, cited_id, content_type, table_row, config
    )
    window_params = _build_window_params(builder)
    return await _build_window_content(window_params, table_repo)


async def run_ordered_blocks(
    params: _RunParams,
    ordered_block_repo: Any,
    table_repo: Any,
    config: ContextWindowConfig,
    step_result_factory: type[StepResult],
) -> StepResult:
    """Run the ordered blocks content fetching."""
    result = await _fetch_window_content(
        ordered_block_repo, table_repo, params, config, step_result_factory
    )
    if result is None:
        return step_result_factory.stop_with_not_available(params.context)
    text, tables_list, window_blocks, window = result
    _apply_ordered_blocks_context(params.context, text, tables_list, window_blocks, window)
    return step_result_factory.continue_(params.context)


def _table_to_payload(table: Any) -> Any:
    if table is None:
        return None
    table_id = _get_attr(table, 'table_id', 'id', 'table')
    payload = _get_attr(table, 'payload', 'data', 'payload_json')
    if not isinstance(payload, dict):
        payload = table
    html = _get_attr(table, 'html', 'html_text', 'table_html', 'html_content')
    page = _get_attr(table, 'page', 'page_number')
    return {
        'table_id': None if table_id is None else str(table_id),
        'id': None if table_id is None else str(table_id),
        'payload': payload,
        'data': payload,
        'structured': payload,
        'json': payload,
        'html': html,
        'html_text': html,
        'table_html': html,
        'needs_review': bool(_get_attr(table, 'needs_review')),
        'page': page,
        'page_number': page,
        'index': _get_attr(table, 'index', 'table_index', default=0),
    }


def _table_text(table_payload: Any) -> str:
    if not isinstance(table_payload, dict):
        return ''
    payload = table_payload.get('payload')
    if not isinstance(payload, dict):
        return ''
    rows = payload.get('rows')
    if not isinstance(rows, list):
        return ''
    lines = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            lines.append(' | '.join(str(x) for x in row))
        else:
            lines.append(str(row))
    return '\n'.join(lines)


__all__ = [
    '_WindowContentParams',
    '_build_window_content',
    '_determine_content_type',
    '_fetch_all_blocks',
    '_parse_locator',
    '_table_text',
    '_table_to_payload',
    'run_ordered_blocks',
]
