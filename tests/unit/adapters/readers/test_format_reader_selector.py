"""Unit tests for format-driven reader selection (issue #566)."""

from __future__ import annotations

import pytest

from finsight.adapters.readers.format_reader_selector import (
    FormatReaderSelector,
    UnsupportedFormatError,
)


class _Reader:
    def __init__(self, name: str) -> None:
        self.name = name

    async def read(self, company_id: object, content: object = None, **kwargs: object) -> object:
        return {'reader': self.name, 'company_id': company_id, 'content': content}


def _selector() -> FormatReaderSelector:
    return FormatReaderSelector(
        pdf_reader=_Reader('pdf'),
        excel_reader=_Reader('excel'),
        csv_reader=_Reader('csv'),
        tsv_reader=_Reader('tsv'),
        docx_reader=_Reader('docx'),
    )


@pytest.mark.parametrize(
    ('filename', 'expected'),
    [
        ('report.pdf', 'pdf'),
        ('budget.xlsx', 'excel'),
        ('budget.xls', 'excel'),
        ('bank.csv', 'csv'),
        ('bank.tsv', 'tsv'),
        ('contract.docx', 'docx'),
    ],
)
def test_select_reader_routes_by_extension(filename: str, expected: str) -> None:
    selector = _selector()

    reader = selector.select_reader(filename=filename)

    assert reader.name == expected


@pytest.mark.parametrize(
    ('content_type', 'expected'),
    [
        ('application/pdf', 'pdf'),
        ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'excel'),
        ('text/csv', 'csv'),
        ('text/tab-separated-values', 'tsv'),
        (
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'docx',
        ),
    ],
)
def test_select_reader_routes_by_content_type(content_type: str, expected: str) -> None:
    selector = _selector()

    reader = selector.select_reader(content_type=content_type)

    assert reader.name == expected


def test_select_reader_raises_for_unknown_format() -> None:
    selector = _selector()

    with pytest.raises(UnsupportedFormatError):
        selector.select_reader(filename='archive.zip')
