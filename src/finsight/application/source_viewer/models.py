from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SourceViewerResult:
    schema_version: int = 1
    status: str = 'available'
    document_id: Any = None
    document_title: Any = None
    document_version: Any = None
    version_number: Any = None
    page_number: Any = None
    page_count: Any = None
    sheet_name: Any = None
    category: Any = None
    period: Any = None
    document_status: Any = None
    needs_review: bool = False
    needs_review_reason: Any = None
    newer_version_available: bool = False
    newer_version_id: Any = None
    original_available: bool = False
    citation_locator: Any = None
    blocks: list[Any] = field(default_factory=list)
    tables: list[Any] = field(default_factory=list)
    highlight: Any = None
    highlights: list[Any] = field(default_factory=list)
    # internal/non-contract fields kept for pipeline/original flow
    outcome: str = 'success'
    result: str = 'available'
    original_link: Any = None
    original_link_expires_at: Any = None
    error_kind: str | None = None
    trace_id: Any = None
    company_id: Any = None
    user_id: Any = None
    role: Any = None
    # legacy/internal compat (NOT emitted by to_dict)
    content_type: str = 'text'
    text: str = ''
    table: Any = None
    version_id: Any = None
    page: Any = None
    locator: Any = None
    citation: Any = None
    title: Any = None
    version: Any = None

    def __post_init__(self) -> None:
        if self.result == 'available' and self.status != 'available':
            self.result = self.status

    def __getitem__(self, key: str) -> Any:
        mapping = self.to_dict()
        if key not in mapping:
            raise KeyError(key)
        return mapping[key]

    def __contains__(self, key: object) -> bool:
        return key in self.to_dict()

    def keys(self) -> Any:
        return self.to_dict().keys()

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)

    def to_dict(self, *args: Any, **kwargs: Any) -> Any:
        return self._to_dict_impl(*args, **kwargs)

    def _to_dict_impl(self) -> dict[str, Any]:
        # v1 contract: no legacy fields, no sensitive identity fields.
        return {
            'schema_version': self.schema_version,
            'status': self.status,
            'document_id': self.document_id,
            'document_title': self.document_title,
            'document_version': self.document_version,
            'version_number': self.version_number,
            'page_number': self.page_number,
            'page_count': self.page_count,
            'sheet_name': self.sheet_name,
            'category': self.category,
            'period': self.period,
            'document_status': self.document_status,
            'needs_review': bool(self.needs_review),
            'needs_review_reason': self.needs_review_reason,
            'newer_version_available': bool(self.newer_version_available),
            'newer_version_id': self.newer_version_id,
            'original_available': bool(self.original_available),
            'citation_locator': self.citation_locator,
            'blocks': list(self.blocks or []),
            'tables': list(self.tables or []),
            'highlight': self.highlight,
            'highlights': list(self.highlights or []),
        }


__all__ = ['SourceViewerResult']
