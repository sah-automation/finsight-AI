"""Response contracts for source viewer endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SourceViewerHighlight(BaseModel):
    """Highlight range for source viewer content."""

    model_config = ConfigDict(populate_by_name=True, extra='allow')

    start_char: int | None = Field(default=None, alias='start_char')
    end_char: int | None = Field(default=None, alias='end_char')
    char_start: int | None = Field(default=None, alias='char_start')
    char_end: int | None = Field(default=None, alias='char_end')
    start: int | None = Field(default=None, alias='start')
    end: int | None = Field(default=None, alias='end')
    s: int | None = Field(default=None, alias='s')
    e: int | None = Field(default=None, alias='e')


class SourceViewerTable(BaseModel):
    """Table data for source viewer."""

    model_config = ConfigDict(populate_by_name=True, extra='allow')

    table_id: str | None = Field(default=None, alias='table_id')
    id: str | None = Field(default=None, alias='id')
    page: int | None = Field(default=None, alias='page')
    page_number: int | None = Field(default=None, alias='page_number')
    headers: list[str] | None = Field(default=None, alias='headers')
    rows: list[list[str] | dict[str, Any]] | None = Field(default=None, alias='rows')
    data: Any | None = Field(default=None, alias='data')
    text: str | None = Field(default=None, alias='text')
    needs_review: bool | None = Field(default=None, alias='needs_review')


class SourceViewerResponse(BaseModel):
    """Source viewer content response."""

    model_config = ConfigDict(populate_by_name=True, extra='allow')

    status: str = Field(description='Availability status: available or not_available')
    document_id: str | None = Field(default=None, alias='document_id')
    document_title: str | None = Field(default=None, alias='document_title')
    title: str | None = Field(default=None, alias='title')
    document_version: str | int | None = Field(default=None, alias='document_version')
    version: str | int | None = Field(default=None, alias='version')
    version_number: str | int | None = Field(default=None, alias='version_number')
    version_id: str | None = Field(default=None, alias='version_id')
    page_number: int | str | None = Field(default=None, alias='page_number')
    page: int | str | None = Field(default=None, alias='page')
    content_type: str | None = Field(default=None, alias='content_type')
    text: str | None = Field(default=None, alias='text')
    table: SourceViewerTable | None = Field(default=None, alias='table')
    tables: list[SourceViewerTable] | None = Field(default=None, alias='tables')
    highlight: SourceViewerHighlight | None = Field(default=None, alias='highlight')
    needs_review: bool | None = Field(default=None, alias='needs_review')
    newer_version_available: bool | None = Field(default=None, alias='newer_version_available')
    newer_version_id: str | None = Field(default=None, alias='newer_version_id')
    original_available: bool | None = Field(default=None, alias='original_available')
    original_link: str | None = Field(default=None, alias='original_link')
    citation: str | None = Field(default=None, alias='citation')
    citation_locator: str | None = Field(default=None, alias='citation_locator')
    locator: str | None = Field(default=None, alias='locator')
    company_id: str | None = Field(default=None, alias='company_id')
    user_id: str | None = Field(default=None, alias='user_id')
    role: str | None = Field(default=None, alias='role')
    trace_id: str | None = Field(default=None, alias='trace_id')
    outcome: str | None = Field(default=None, alias='outcome')
    result: str | None = Field(default=None, alias='result')
    category: str | None = Field(default=None, alias='category')
    period: str | None = Field(default=None, alias='period')
    document_status: str | None = Field(default=None, alias='document_status')


class SourceViewerOriginalResponse(BaseModel):
    """Original document link response."""

    model_config = ConfigDict(populate_by_name=True, extra='allow')

    status: str = Field(default='available', description='Availability status')
    original_link: str = Field(description='Signed URL to the original document')
    original_available: bool = Field(default=True, description='Whether original is available')
