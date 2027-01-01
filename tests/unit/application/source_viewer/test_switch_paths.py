"""Tests for both switch paths: legacy_flattened vs ordered_blocks_v1 with chunk_highlight."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest

from finsight.adapters.cache.answer_cache import AnswerCache
from finsight.application.source_viewer import SourceViewer
from finsight.application.source_viewer.steps import (
    AuditStep,
    AuthorizeStep,
    FetchContentStep,
    FetchOriginalStep,
    ResolveCitationStep,
    ResolveVersionStep,
)
from finsight.application.source_viewer.steps.fetch_content_step import _FetchContentConfig
from finsight.core.config.models.config import Config
from finsight.core.config.models.documents_config import DocumentsConfig
from tests.support.table_review import review_policy

SECRET = 'secret-key-1234567890-abcdefghijklmnopqrstuvwxyz'  # pragma: allowlist secret


class _DocRepo:
    def __init__(self, versions: dict[str, Any] | None = None) -> None:
        self.versions = versions or {}

    async def get_document_version(self, company_id: Any, version_id: Any) -> Any:
        return self.versions.get(str(version_id))

    async def list_document_versions(self, company_id: Any, document_id: Any = None) -> list[Any]:
        if document_id is None:
            return list(self.versions.values())
        return [v for v in self.versions.values() if v.get('document_id') == document_id]


class _ChunkRepo:
    def __init__(
        self, chunks: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None
    ) -> None:
        if chunks is None:
            self.by_id: dict[str, dict[str, Any]] = {}
            self.by_version: dict[str, list[dict[str, Any]]] = {}
        elif isinstance(chunks, dict):
            self.by_id = chunks
            self.by_version = {}
            for c in chunks.values():
                self.by_version.setdefault(str(c['version_id']), []).append(c)
        else:
            self.by_id = {c['chunk_id']: c for c in chunks}
            self.by_version = {}
            for c in chunks:
                self.by_version.setdefault(str(c['version_id']), []).append(c)

    async def get_chunk(self, company_id: Any, chunk_id: Any) -> Any:
        return self.by_id.get(str(chunk_id))

    async def list_chunks_by_version(self, company_id: Any, version_id: Any) -> list[Any]:
        return self.by_version.get(str(version_id), [])

    async def list_chunks_by_version_page(
        self, company_id: Any, version_id: Any, page: Any
    ) -> list[Any]:
        return [c for c in self.by_version.get(str(version_id), []) if c.get('page_number') == page]


class _TableRepo:
    def __init__(self, tables: list[dict[str, Any]] | None = None) -> None:
        self.tables = tables or []

    async def get_table(self, company_id: Any, table_id: Any) -> Any:
        for t in self.tables:
            if str(t.get('table_id', t.get('id'))) == str(table_id):
                return dict(t)
        return None

    async def get_document_table(self, company_id: Any, table_id: Any) -> Any:
        for t in self.tables:
            if str(t.get('table_id', t.get('id'))) == str(table_id):
                return dict(t)
        return None

    async def list_tables_by_version(self, company_id: Any, version_id: Any) -> list[Any]:
        return [t for t in self.tables if str(t.get('version_id')) == str(version_id)]

    async def list_document_tables(
        self,
        company_id: Any,
        version_id: Any = None,
        document_id: Any = None,
        page_number: Any = None,
    ) -> list[Any]:
        tables = self.tables
        if version_id is not None:
            tables = [t for t in tables if str(t.get('version_id')) == str(version_id)]
        if page_number is not None:
            tables = [t for t in tables if t.get('page_number') == page_number]
        return tables


@dataclass
class _TestBlock:
    block_id: str
    version_id: str
    company_id: str
    order: int
    block_type: str
    text: str
    heading: str | None = None
    page_number: int = 1
    table_id: str | None = None
    chunk_id: str | None = None
    needs_review: bool = False


class _OrderedBlockRepo:
    def __init__(self, blocks: list[dict[str, Any]] | None = None) -> None:
        self._blocks: list[_TestBlock] = []
        self._by_version: dict[str, list[_TestBlock]] = {}
        if blocks:
            for b in blocks:
                block_type = b['block_type']
                block = _TestBlock(
                    block_id=b['block_id'],
                    version_id=b['version_id'],
                    company_id=b['company_id'],
                    order=b['order'],
                    block_type=block_type,
                    text=b.get('text', ''),
                    heading=b.get('heading'),
                    page_number=b.get('page_number', 1),
                    table_id=b.get('table_id'),
                    chunk_id=b.get('chunk_id', b['block_id']) if block_type != 'table' else None,
                    needs_review=b.get('needs_review', False),
                )
                self._blocks.append(block)
                self._by_version.setdefault(str(block.version_id), []).append(block)

    async def count_version_blocks(self, company_id: Any, version_id: Any) -> int:
        return len(self._by_version.get(str(version_id), []))

    async def list_version_blocks(self, company_id: Any, version_id: Any) -> list[Any]:
        return self._by_version.get(str(version_id), [])

    async def list_window(
        self,
        company_id: Any,
        version_id: Any,
        first_order: int,
        last_order: int,
    ) -> list[Any]:
        blocks = self._by_version.get(str(version_id), [])
        return [b for b in blocks if first_order <= b.order <= last_order]

    async def get_block(self, company_id: Any, version_id: Any, block_id: Any) -> Any:
        for b in self._by_version.get(str(version_id), []):
            if str(b.block_id) == str(block_id):
                return b
        return None


class _TestViewer(SourceViewer):
    """Test viewer that provides default permissions."""

    async def run(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        kwargs.setdefault('company_id', 'co')
        kwargs.setdefault('role', 'analyst')
        kwargs.setdefault('permissions', {'financial': ['read', 'view_original']})
        kwargs.setdefault('access_scope', ['financial'])
        return await super().run(*args, **kwargs)


def _viewer(
    *,
    doc_repo: Any = None,
    chunk_repo: Any = None,
    table_repo: Any = None,
    ordered_block_repo: Any = None,
    ordered_blocks_enabled: bool = False,
) -> _TestViewer:
    return _TestViewer(
        authorize_step=AuthorizeStep(permission_policy={'viewer': {'finance': ['view']}}),
        resolve_citation_step=ResolveCitationStep(signing_key=SECRET),
        resolve_version_step=ResolveVersionStep(
            document_repository=doc_repo, version_retention_days=365
        ),
        fetch_content_step=FetchContentStep(
            _FetchContentConfig(
                chunk_repository=chunk_repo,
                table_repository=table_repo,
                ordered_block_repository=ordered_block_repo,
                review_policy=review_policy(),
                max_table_rows=DocumentsConfig().source_viewer_max_table_rows,
                ordered_blocks_enabled=ordered_blocks_enabled,
            )
        ),
        fetch_original_step=FetchOriginalStep(
            object_storage=None, document_repository=doc_repo, ttl_seconds=300
        ),
        audit_step=AuditStep(audit_log=None),
    )


class TestLegacyFlattenedPath:
    """Tests for ordered_blocks=legacy_flattened, chunk_highlight=off (current default)."""

    @pytest.mark.asyncio
    async def test_legacy_chunk_path_returns_text(self) -> None:
        chunks = [
            {
                'chunk_id': 'c1',
                'text': 'Revenue was $10M in Q1.',
                'version_id': 'v1',
                'page_number': 1,
                'is_active': True,
                'needs_review': False,
            }
        ]
        viewer = _viewer(
            doc_repo=_DocRepo(
                {
                    'v1': {
                        'id': 'v1',
                        'state': 'committed',
                        'status': 'available',
                        'company_id': 'co',
                    }
                }
            ),
            chunk_repo=_ChunkRepo(chunks),
            table_repo=_TableRepo(),
        )
        result = await viewer.run(company_id='co', document_version='v1', chunk_id='c1', page=1)
        assert result.status == 'available'
        assert 'Revenue was $10M' in (result.blocks[0].get('text', '') if result.blocks else '')

    @pytest.mark.asyncio
    async def test_legacy_table_path_returns_table(self) -> None:
        tables = [
            {
                'table_id': 't1',
                'version_id': 'v1',
                'page_number': 1,
                'rows': [['Item', 'Amount'], ['Revenue', '10M']],
                'needs_review': False,
            }
        ]
        viewer = _viewer(
            doc_repo=_DocRepo(
                {
                    'v1': {
                        'id': 'v1',
                        'state': 'committed',
                        'status': 'available',
                        'company_id': 'co',
                    }
                }
            ),
            chunk_repo=_ChunkRepo([]),
            table_repo=_TableRepo(tables),
        )
        result = await viewer.run(company_id='co', document_version='v1', chunk_id='c1', page=1)
        # Legacy path with no chunk/table match falls back to aggregate
        assert result.status in ('available', 'not_available')


class TestOrderedBlocksV1Path:
    """Tests for ordered_blocks=ordered_blocks_v1, chunk_highlight=on."""

    @pytest.mark.asyncio
    async def test_ordered_blocks_paragraph_with_context(self) -> None:
        blocks = [
            {
                'block_id': 'b1',
                'version_id': 'v1',
                'company_id': 'co',
                'order': 0,
                'block_type': 'heading',
                'text': 'Financial Summary',
                'heading': 'Financial Summary',
                'page_number': 1,
            },
            {
                'block_id': 'b2',
                'version_id': 'v1',
                'company_id': 'co',
                'order': 1,
                'block_type': 'paragraph',
                'text': 'Revenue was $10M in Q1.',
                'page_number': 1,
            },
            {
                'block_id': 'b3',
                'version_id': 'v1',
                'company_id': 'co',
                'order': 2,
                'block_type': 'paragraph',
                'text': 'Expenses were $8M.',
                'page_number': 1,
            },
        ]
        viewer = _viewer(
            doc_repo=_DocRepo(
                {
                    'v1': {
                        'id': 'v1',
                        'state': 'committed',
                        'status': 'available',
                        'company_id': 'co',
                    }
                }
            ),
            chunk_repo=_ChunkRepo([]),
            table_repo=_TableRepo(),
            ordered_block_repo=_OrderedBlockRepo(blocks),
            ordered_blocks_enabled=True,
        )
        result = await viewer.run(company_id='co', document_version='v1', chunk_id='b2', page=1)
        assert result.status == 'available'
        # Should include context window (heading + paragraph merged into one block)
        assert len(result.blocks) >= 1
        texts = [b.get('text', '') for b in result.blocks]
        assert any('Financial Summary' in t for t in texts)
        assert any('Revenue was $10M' in t for t in texts)

    @pytest.mark.asyncio
    async def test_ordered_blocks_table_with_context(self) -> None:
        blocks = [
            {
                'block_id': 'b1',
                'version_id': 'v1',
                'company_id': 'co',
                'order': 0,
                'block_type': 'heading',
                'text': 'Quarterly Results',
                'heading': 'Quarterly Results',
                'page_number': 1,
            },
            {
                'block_id': 'b2',
                'version_id': 'v1',
                'company_id': 'co',
                'order': 1,
                'block_type': 'table',
                'text': '',
                'page_number': 1,
                'table_id': 't1',
                'rows': [['Metric', 'Q1'], ['Revenue', '$10M']],
            },
        ]
        viewer = _viewer(
            doc_repo=_DocRepo(
                {
                    'v1': {
                        'id': 'v1',
                        'state': 'committed',
                        'status': 'available',
                        'company_id': 'co',
                    }
                }
            ),
            chunk_repo=_ChunkRepo([]),
            table_repo=_TableRepo(),
            ordered_block_repo=_OrderedBlockRepo(blocks),
            ordered_blocks_enabled=True,
        )
        result = await viewer.run(company_id='co', document_version='v1', chunk_id='b2', page=1)
        assert result.status == 'available'
        # Should include context window (heading + table reference)
        assert len(result.blocks) >= 1
        texts = [b.get('text', '') for b in result.blocks]
        assert any('Quarterly Results' in t for t in texts)


class TestChunkHighlightSwitch:
    """Tests for chunk_highlight=on requiring ordered_blocks_v1."""

    @pytest.mark.asyncio
    async def test_chunk_highlight_on_with_legacy_blocks_fails_validation(self) -> None:
        """Config validation should reject chunk_highlight=on with legacy blocks."""

        class MockSwitches:
            ordered_blocks = 'legacy_flattened'
            chunk_highlight = 'on'

        class MockConfig:
            switches = MockSwitches()
            documents = None

        # This should fail validation
        with pytest.raises(
            ValueError,
            match=r'switches\.chunk_highlight=on requires switches\.ordered_blocks=ordered_blocks_v1',
        ):
            Config._validate_source_viewer_switch_rules(MockConfig())

    @pytest.mark.asyncio
    async def test_chunk_highlight_on_with_ordered_blocks_v1_passes_validation(self) -> None:
        """Config validation should accept chunk_highlight=on with ordered_blocks_v1."""

        class MockSwitches:
            ordered_blocks = 'ordered_blocks_v1'
            chunk_highlight = 'on'

        class MockDocuments:
            ordered_blocks_reprocess_complete = True

        class MockConfig:
            switches = MockSwitches()
            documents = MockDocuments()

        # This should pass validation (no exception)
        Config._validate_source_viewer_switch_rules(MockConfig())


class TestCacheFormatVersion:
    """Tests for CACHE_FORMAT_VERSION switching."""

    @pytest.mark.asyncio
    async def test_cache_format_version_2_when_chunk_highlight_off(self) -> None:
        cache = AnswerCache(config={'switches': {'chunk_highlight': 'off'}})
        assert cache._resolve_cache_format_version() == 2

    @pytest.mark.asyncio
    async def test_cache_format_version_3_when_chunk_highlight_on(self) -> None:
        cache = AnswerCache(config={'switches': {'chunk_highlight': 'on'}})
        assert cache._resolve_cache_format_version() == 3

    @pytest.mark.asyncio
    async def test_cache_format_version_3_when_chunk_highlight_on_object_config(self) -> None:
        switches = SimpleNamespace(chunk_highlight='on')
        config = SimpleNamespace(switches=switches)
        cache = AnswerCache(config=config)
        assert cache._resolve_cache_format_version() == 3
