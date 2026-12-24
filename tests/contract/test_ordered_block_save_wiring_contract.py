"""Contract: SaveStep writes ordered blocks inside the version transaction."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from finsight.application.ingest_document.save_step import SaveStep
from finsight.core.types import CompanyId
from finsight.domain.entities.chunk import Chunk
from finsight.domain.value_objects.reader_result import ReaderResult
from tests.support.table_review import review_policy

COMPANY = CompanyId('company-a')


class _RecordingUnitOfWork:
    def __init__(self, *, fail_on: str | None = None) -> None:
        self.events: list[str] = []
        self.fail_on = fail_on

    async def begin(self) -> Any:
        self.events.append('begin')
        return self

    async def commit(self) -> None:
        self.events.append('commit')
        if self.fail_on == 'commit':
            raise RuntimeError('commit failed')

    async def rollback(self) -> None:
        self.events.append('rollback')


class _OrderedBlockRepo:
    def __init__(self, uow: _RecordingUnitOfWork, *, fail: bool = False) -> None:
        self.uow = uow
        self.fail = fail
        self.calls: list[tuple[CompanyId, list[Any], list[str]]] = []

    async def upsert_version_blocks(self, company_id: CompanyId, blocks: list[Any]) -> int:
        if self.fail:
            raise RuntimeError('ordered block write failed')
        self.calls.append((company_id, list(blocks), list(self.uow.events)))
        return len(blocks)


class _TableRepo:
    def __init__(self) -> None:
        self.saved: list[Any] = []

    async def upsert_document_tables(self, company_id: Any, tables: Any) -> Any:
        self.saved.extend(tables or [])
        return list(tables or [])


def _chunk(text: str, ordinal: int) -> Chunk:
    return Chunk.create(
        company_id=COMPANY,
        document_id='document-a',
        version_id='version-1',
        text=text,
        ordinal=ordinal,
    )


def _reader_result(lead: str = '') -> ReaderResult:
    first = f'{lead}Terms apply.' if lead else 'Terms apply.'
    flat = f'{first}\nProduct\tUnit price (USD)\nWidget\t10 USD\nNet 15 days.'
    return ReaderResult(
        text=flat,
        ordered_stream=[
            {'kind': 'paragraph', 'text': first, 'flat_text': first},
            {
                'kind': 'table',
                'table_id': 'table-1',
                'row_start': 0,
                'row_end': 1,
                'flat_text': 'Product\tUnit price (USD)\nWidget\t10 USD',
            },
            {'kind': 'paragraph', 'text': 'Net 15 days.', 'flat_text': 'Net 15 days.'},
        ],
    )


def _context(
    reader_result: ReaderResult, chunk: Chunk, *, version_id: str = 'version-1'
) -> SimpleNamespace:
    tables = [
        SimpleNamespace(
            table_id='table-1',
            payload={
                'table_id': 'table-1',
                'headers': ['Product', 'Unit price (USD)'],
                'rows': [['Product', 'Unit price (USD)'], ['Widget', '10 USD']],
            },
        )
    ]
    return SimpleNamespace(
        company_id=str(COMPANY),
        version_id=version_id,
        document_id='document-a',
        key=f'{COMPANY}/documents/document-a/versions/{version_id}',
        version=SimpleNamespace(document_id='document-a', state='processing'),
        chunks=[chunk.text],
        chunk_entities=[chunk],
        vectors=[[0.1, 0.2]],
        metrics=[],
        reader_result=reader_result,
        document_tables=tables,
    )


class TestOrderedBlockSaveWiringContract:
    def test_save_step_stores_ordered_blocks_inside_version_transaction(self) -> None:
        uow = _RecordingUnitOfWork()
        ordered_repo = _OrderedBlockRepo(uow)
        step = SaveStep(
            document_ordered_block_repository=ordered_repo,
            document_table_repository=_TableRepo(),
            config=None,
            review_policy=review_policy(),
            unit_of_work=uow,
        )
        chunk = _chunk('Terms apply.\nProduct\tUnit price (USD)\nWidget\t10 USD', 0)
        ctx = _context(_reader_result(), chunk)

        asyncio.run(step.run(ctx))

        assert len(ordered_repo.calls) == 1
        company, blocks, events = ordered_repo.calls[0]
        assert company == COMPANY
        assert [block.block_type for block in blocks] == ['paragraph', 'table', 'paragraph']
        assert [block.start_char for block in blocks] == [0, 13, 13]
        assert [block.end_char for block in blocks] == [12, 13, 25]
        assert [str(block.chunk_id) if block.chunk_id else None for block in blocks] == [
            str(chunk.chunk_id),
            str(chunk.chunk_id),
            None,
        ]
        assert (blocks[0].chunk_body_start, blocks[0].chunk_body_end) == (0, 12)
        assert (blocks[1].table_row_start, blocks[1].table_row_end) == (0, 1)
        assert (blocks[2].chunk_body_start, blocks[2].chunk_body_end) == (None, None)
        assert (blocks[0].first_block_order, blocks[0].last_block_order) == (0, 1)
        assert 'begin' in events and 'commit' not in events
        assert ctx.status == 'committed'

    def test_save_step_recomputes_order_for_changed_layout(self) -> None:
        uow = _RecordingUnitOfWork()
        ordered_repo = _OrderedBlockRepo(uow)
        step = SaveStep(
            document_ordered_block_repository=ordered_repo,
            document_table_repository=_TableRepo(),
            config=None,
            review_policy=review_policy(),
            unit_of_work=uow,
        )
        first_chunk = _chunk('Terms apply.\nProduct\tUnit price (USD)\nWidget\t10 USD', 0)
        first_ctx = _context(_reader_result(), first_chunk, version_id='version-1')
        asyncio.run(step.run(first_ctx))

        second_chunk = _chunk('Preface note.\nTerms apply.\nProduct\tUnit price (USD)', 0)
        second_ctx = _context(
            _reader_result(lead='Preface note.\n'), second_chunk, version_id='version-2'
        )
        asyncio.run(step.run(second_ctx))

        assert len(ordered_repo.calls) == 2
        second_blocks = ordered_repo.calls[1][1]
        assert [block.text for block in second_blocks] == [
            'Preface note.\nTerms apply.',
            None,
            'Net 15 days.',
        ]
        assert [block.block_order for block in second_blocks] == [0, 1, 2]
        assert (second_blocks[0].start_char, second_blocks[0].end_char) == (0, 26)
        assert (second_blocks[1].start_char, second_blocks[1].end_char) == (27, 27)

    def test_save_step_rollback_on_ordered_block_failure(self) -> None:
        uow = _RecordingUnitOfWork()
        ordered_repo = _OrderedBlockRepo(uow, fail=True)
        step = SaveStep(
            document_ordered_block_repository=ordered_repo,
            document_table_repository=_TableRepo(),
            config=None,
            review_policy=review_policy(),
            unit_of_work=uow,
        )
        chunk = _chunk('Terms apply.\nProduct\tUnit price (USD)\nWidget\t10 USD', 0)
        ctx = _context(_reader_result(), chunk)

        with pytest.raises(RuntimeError, match='ordered block write failed'):
            asyncio.run(step.run(ctx))

        assert uow.events.count('rollback') >= 1
        assert 'commit' not in uow.events
