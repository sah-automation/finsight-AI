"""Performance fixture for ordered-blocks window reads (20k blocks)."""

from __future__ import annotations

import time
from dataclasses import dataclass

import pytest


@dataclass
class _PerfBlock:
    block_id: str
    version_id: str
    company_id: str
    order: int
    block_type: str
    text: str
    heading: str | None = None
    page_number: int = 1


class _PerfOrderedBlockRepo:
    """In-memory repo with 20k blocks for window-read benchmarking."""

    def __init__(self, num_blocks: int = 20000) -> None:
        self._blocks: list[_PerfBlock] = []
        self._by_version: dict[str, list[_PerfBlock]] = {}
        self._build_blocks(num_blocks)

    def _build_blocks(self, num_blocks: int) -> None:
        company_id = 'perf-company'
        version_id = 'perf-version'
        block_types = ['paragraph', 'heading', 'table', 'paragraph', 'paragraph']
        for i in range(num_blocks):
            block = _PerfBlock(
                block_id=f'b{i:05d}',
                version_id=version_id,
                company_id=company_id,
                order=i,
                block_type=block_types[i % len(block_types)],
                text=f'Block {i} text content for window read benchmark. ' * 3,
                heading=f'Section {i // 100}' if i % 100 == 0 else None,
                page_number=(i // 50) + 1,
            )
            self._blocks.append(block)
            self._by_version.setdefault(version_id, []).append(block)

    async def count_version_blocks(self, company_id: str, version_id: str) -> int:
        return len(self._by_version.get(version_id, []))

    async def list_window(
        self,
        company_id: str,
        version_id: str,
        first_order: int,
        last_order: int,
    ) -> list[_PerfBlock]:
        blocks = self._by_version.get(version_id, [])
        return [b for b in blocks if first_order <= b.order <= last_order]

    async def get_block(
        self,
        company_id: str,
        version_id: str,
        block_id: str,
    ) -> _PerfBlock | None:
        for b in self._by_version.get(version_id, []):
            if b.block_id == block_id:
                return b
        return None


@pytest.fixture
def perf_ordered_block_repo() -> _PerfOrderedBlockRepo:
    """Repository with 20,000 blocks for window-read performance testing."""
    return _PerfOrderedBlockRepo(20000)


class TestOrderedBlocksWindowReadPerf:
    """Window-read performance with 20k blocks."""

    @pytest.mark.perf
    @pytest.mark.asyncio
    async def test_list_window_100_blocks_from_20k(
        self, perf_ordered_block_repo: _PerfOrderedBlockRepo
    ) -> None:
        """Reading a 100-block window from 20k blocks should be fast."""
        repo = perf_ordered_block_repo

        # Warm-up
        await repo.list_window('perf-company', 'perf-version', 0, 99)

        # Measured run
        start = time.perf_counter()
        for _ in range(10):
            blocks = await repo.list_window('perf-company', 'perf-version', 5000, 5099)
            assert len(blocks) == 100
        elapsed_ms = (time.perf_counter() - start) * 1000

        # Should complete in under 50ms per call (500ms for 10 iterations)
        # This is generous for in-memory; CI may be slower
        assert elapsed_ms < 2000, f'Window read took {elapsed_ms:.1f}ms, expected < 2000ms'

    @pytest.mark.perf
    @pytest.mark.asyncio
    async def test_list_window_1000_blocks_from_20k(
        self, perf_ordered_block_repo: _PerfOrderedBlockRepo
    ) -> None:
        """Reading a 1000-block window from 20k blocks."""
        repo = perf_ordered_block_repo

        start = time.perf_counter()
        for _ in range(5):
            blocks = await repo.list_window('perf-company', 'perf-version', 10000, 10999)
            assert len(blocks) == 1000
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 5000, f'Window read took {elapsed_ms:.1f}ms, expected < 5000ms'

    @pytest.mark.perf
    @pytest.mark.asyncio
    async def test_count_version_blocks_20k(
        self, perf_ordered_block_repo: _PerfOrderedBlockRepo
    ) -> None:
        """Counting 20k blocks should be fast."""
        repo = perf_ordered_block_repo

        start = time.perf_counter()
        for _ in range(100):
            count = await repo.count_version_blocks('perf-company', 'perf-version')
            assert count == 20000
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 1000, f'Count took {elapsed_ms:.1f}ms, expected < 1000ms'

    @pytest.mark.perf
    @pytest.mark.asyncio
    async def test_get_block_from_20k(self, perf_ordered_block_repo: _PerfOrderedBlockRepo) -> None:
        """Single block lookup from 20k blocks."""
        repo = perf_ordered_block_repo

        start = time.perf_counter()
        for i in range(0, 20000, 100):
            block = await repo.get_block('perf-company', 'perf-version', f'b{i:05d}')
            assert block is not None
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 2000, f'Get block took {elapsed_ms:.1f}ms, expected < 2000ms'
