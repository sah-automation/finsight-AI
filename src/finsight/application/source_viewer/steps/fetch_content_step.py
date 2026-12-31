"""Deep module: content fetch (chunks and tables) step."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from finsight.application.source_viewer._step_helpers import (
    _as_int,
    _get_attr,
)
from finsight.application.source_viewer.context_window_config import ContextWindowConfig
from finsight.application.source_viewer.step_result import StepResult
from finsight.application.source_viewer.steps._legacy_content import (
    _LegacyContentDeps,
    run_aggregate,
    run_chunk,
    run_table,
)
from finsight.application.source_viewer.steps._ordered_blocks import (
    _RunParams,
    run_ordered_blocks,
)

if TYPE_CHECKING:
    from finsight.application.source_viewer.source_viewer_context import SourceViewerContext

_TABLE_ID_HINT = 'table'

logger = logging.getLogger(__name__)


@dataclass
class _ExtractedParams:
    company_id: Any
    version_id: Any
    document_id: Any
    page: Any
    table_id: Any
    chunk_id: Any
    supplied: Any


@dataclass
class _FetchContentConfig:
    chunk_repository: Any = None
    table_repository: Any = None
    ordered_block_repository: Any = None
    max_table_rows: int | None = None
    review_policy: Any = None
    context_window_config: ContextWindowConfig | None = None
    ordered_blocks_enabled: bool = False


class FetchContentStep:
    """Retrieve the text and tables for the resolved version."""

    def __init__(self, config: _FetchContentConfig) -> None:
        self._repos = {
            'chunk': config.chunk_repository,
            'table': config.table_repository,
            'ordered_block': config.ordered_block_repository,
        }
        self._max_table_rows = config.max_table_rows
        self._review_policy = config.review_policy
        self._context_window_config = config.context_window_config or ContextWindowConfig()
        self._ordered_blocks_enabled = config.ordered_blocks_enabled
        self._legacy_deps = _LegacyContentDeps(
            chunk_repo=self._repos.get('chunk'),
            table_repo=self._repos.get('table'),
            max_table_rows=self._max_table_rows,
            review_policy=self._review_policy,
        )

    def _t_type(self, context: SourceViewerContext) -> Any:
        value = _get_attr(context, 't_type', 'type', 'content_type_hint')
        if value is not None:
            return value
        locator_payload = context.locator_payload
        if isinstance(locator_payload, dict):
            return locator_payload.get('t')
        return None

    def _ensure_highlight(self, context: SourceViewerContext) -> None:
        if context.highlight is not None:
            return
        locator_payload = context.locator_payload
        if not isinstance(locator_payload, dict):
            return
        start = _as_int(locator_payload.get('s'))
        end = _as_int(locator_payload.get('e'))
        if start is None and end is None:
            return
        context.highlight = {
            'start_char': start,
            'end_char': end,
            'char_start': start,
            'char_end': end,
            'start': start,
            'end': end,
            's': start,
            'e': end,
        }

    def _build_run_params(self, context: SourceViewerContext, ep: _ExtractedParams) -> _RunParams:
        return _RunParams(
            context=context,
            company_id=ep.company_id,
            version_id=ep.version_id,
            document_id=ep.document_id,
            page=ep.page,
            supplied=ep.supplied,
        )

    async def _run_ordered_blocks_path(
        self,
        run_params: _RunParams,
    ) -> StepResult:
        return await run_ordered_blocks(
            params=run_params,
            ordered_block_repo=self._repos.get('ordered_block'),
            table_repo=self._repos.get('table'),
            config=self._context_window_config,
            step_result_factory=StepResult,
        )

    def _extract_request_params(self, context: SourceViewerContext) -> _ExtractedParams:
        company_id = _get_attr(context, 'company_id', 'companyId', 'tenant_id', 'company')
        version_id = _get_attr(context, 'version_id', 'versionId', 'version')
        document_id = _get_attr(context, 'document_id', 'documentId', 'doc_id')
        if document_id is None:
            document_id = _get_attr(context.version_obj, 'document_id', 'documentId', 'doc_id')
        page_raw = _get_attr(context, 'page', 'page_number', 'pageNumber', 'page_no')
        page = _as_int(page_raw) if isinstance(page_raw, str) else page_raw
        table_id = _get_attr(context, 'table_id', 'tableId', 'table')
        chunk_id = _get_attr(context, 'chunk_id', 'chunkId', 'chunk')
        supplied = table_id if table_id is not None else chunk_id
        return _ExtractedParams(
            company_id=company_id,
            version_id=version_id,
            document_id=document_id,
            page=page,
            table_id=table_id,
            chunk_id=chunk_id,
            supplied=supplied,
        )

    def _is_table_request(self, context: SourceViewerContext, table_id: Any, supplied: Any) -> bool:
        t_type = self._t_type(context)
        return (
            table_id is not None
            or (isinstance(t_type, str) and t_type.lower() in {'table', 'tables'})
            or _TABLE_ID_HINT in str(supplied).lower()
        )

    def _should_use_ordered_blocks(self, supplied: Any) -> bool:
        return (
            self._ordered_blocks_enabled
            and self._repos.get('ordered_block') is not None
            and supplied is not None
        )

    async def _dispatch_legacy(
        self,
        run_params: _RunParams,
        supplied: Any,
        table_id: Any,
        context: SourceViewerContext,
    ) -> StepResult:
        if supplied is None:
            return await run_aggregate(run_params, self._legacy_deps)
        if self._is_table_request(context, table_id, supplied):
            return await run_table(run_params, self._legacy_deps)
        return await run_chunk(run_params, self._legacy_deps)

    async def run(self, context: SourceViewerContext) -> StepResult:
        """Execute this pipeline step."""
        context.max_table_rows = self._max_table_rows
        context.review_policy = self._review_policy
        self._ensure_highlight(context)
        ep = self._extract_request_params(context)

        if self._should_use_ordered_blocks(ep.supplied):
            return await self._run_ordered_blocks_path(self._build_run_params(context, ep))

        run_params = self._build_run_params(context, ep)
        return await self._dispatch_legacy(run_params, ep.supplied, ep.table_id, context)


__all__ = ['FetchContentStep', '_FetchContentConfig']
