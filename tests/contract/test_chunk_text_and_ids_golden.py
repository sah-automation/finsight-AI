"""Golden lock: reader text and stable chunk ids never drift with ordered blocks.

Ordered blocks are derived alongside chunking, never by editing the flattened
``ReaderResult.text`` that chunking and vector embeddings use. These five
fixtures stand in for the five existing document types (Word, spreadsheet, CSV,
born-digital PDF, scanned PDF); staging reprocess compares the live golden set
before and after with the same invariant.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import pytest

from finsight.adapters.readers.csv_reader import CsvReader
from finsight.adapters.readers.docx_reader import DocxReader
from finsight.adapters.readers.excel_reader import ExcelReader
from finsight.adapters.readers.pdf_plumber_reader import PdfPlumberReader
from finsight.application.ingest_document.chunk_step import ChunkStep
from finsight.application.ingest_document.chunk_step_operations import _extract_text
from finsight.core.types import CompanyId, DocumentId
from finsight.domain.services.ordered_block_builder import OrderedBlockBuilder
from tests.golden.chunk_text_and_ids_golden import GOLDEN

pytestmark = pytest.mark.contract

_ROOT = Path(__file__).resolve().parents[2]
_READERS: dict[str, Any] = {
    'docx': DocxReader,
    'xlsx': ExcelReader,
    'csv': CsvReader,
    'pdf': PdfPlumberReader,
    'pdf_scan': PdfPlumberReader,
}


def _sha(text: str) -> str:
    return hashlib.sha256((text or '').encode()).hexdigest()


class TestChunkTextAndIdsGolden:
    @pytest.mark.parametrize('document_name', sorted(GOLDEN))
    def test_reader_text_and_stable_chunk_ids_are_unchanged(self, document_name: str) -> None:
        expected = GOLDEN[document_name]
        data = (_ROOT / expected['fixture']).read_bytes()
        reader = _READERS[expected['kind']]()

        reader_result = asyncio.run(
            reader.read(CompanyId('company-a'), data, filename=Path(expected['fixture']).name)
        )
        chunks, entities = ChunkStep()._build_chunks(
            reader_result,
            CompanyId('company-a'),
            DocumentId('doc-1'),
            'v1',
            None,
            None,
        )

        assert _sha(_extract_text(reader_result)) == expected['reader_text_sha256']
        assert len(chunks) == expected['chunk_count']
        assert _sha('\n\n'.join(chunks)) == expected['chunk_text_sha256']
        assert [str(entity.chunk_id) for entity in entities] == expected['chunk_ids']
        assert [entity.content_hash for entity in entities] == expected['chunk_content_hashes']

    def test_ordered_block_builder_never_changes_chunk_text_or_ids(self) -> None:
        expected = GOLDEN['Supply_Contract.docx']
        data = (_ROOT / expected['fixture']).read_bytes()
        reader_result = asyncio.run(
            DocxReader().read(CompanyId('company-a'), data, filename='Supply_Contract.docx')
        )
        before_text = _extract_text(reader_result)
        chunks, entities = ChunkStep()._build_chunks(
            reader_result, CompanyId('company-a'), DocumentId('doc-1'), 'v1', None, None
        )

        blocks = OrderedBlockBuilder().build(
            reader_result,
            entities,
            company_id=CompanyId('company-a'),
            version_id='v1',
            document_id='doc-1',
        )
        assert blocks
        assert _extract_text(reader_result) == before_text
        after_chunks, after_entities = ChunkStep()._build_chunks(
            reader_result, CompanyId('company-a'), DocumentId('doc-1'), 'v1', None, None
        )
        assert after_chunks == chunks
        assert [str(entity.chunk_id) for entity in after_entities] == expected['chunk_ids']
