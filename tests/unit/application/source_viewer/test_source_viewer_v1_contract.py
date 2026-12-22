from __future__ import annotations

import asyncio
from typing import Any

from finsight.application.source_viewer import SourceViewer
from finsight.application.source_viewer.steps.audit_step import AuditStep
from finsight.application.source_viewer.steps.authorize_step import AuthorizeStep
from finsight.application.source_viewer.steps.fetch_content_step import FetchContentStep
from finsight.application.source_viewer.steps.fetch_original_step import FetchOriginalStep
from finsight.application.source_viewer.steps.resolve_citation_step import ResolveCitationStep
from finsight.application.source_viewer.steps.resolve_version_step import ResolveVersionStep
from finsight.core.security.citation_locator import mint_citation_locator

SECRET = 'secret-key-1234567890-abcdefghijklmnopqrstuvwxyz'  # pragma: allowlist secret


class _DocRepo:
    def __init__(self, versions: dict[str, Any]) -> None:
        self.versions = versions

    async def get_document_version(self, company_id: Any, version_id: Any) -> Any:
        return self.versions.get(str(version_id))

    async def list_document_versions(self, company_id: Any, document_id: Any = None) -> list[Any]:
        return [
            v
            for v in self.versions.values()
            if document_id is None or str(v.get('document_id')) == str(document_id)
        ]

    async def get_latest_committed_version(self, company_id: Any, document_id: Any = None) -> Any:
        return next((v for v in self.versions.values() if v.get('state') == 'committed'), None)

    async def get_document(self, company_id: Any, document_id: Any) -> Any:
        return {'title': 'Doc', 'document_id': document_id, 'category': 'finance'}


class _ChunkRepo:
    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self._chunks = chunks
        self._by_id = {str(c['chunk_id']): c for c in chunks}

    async def list_chunks_by_version(
        self, company_id: Any, version_id: Any, include_inactive: bool = False
    ) -> list[Any]:
        return [dict(c) for c in self._chunks if str(c.get('version_id')) == str(version_id)]

    async def get_chunk(self, company_id: Any, chunk_id: Any) -> Any:
        v = self._by_id.get(str(chunk_id))
        return dict(v) if isinstance(v, dict) else None


class _TableRepo:
    async def list_document_tables(
        self,
        company_id: Any,
        version_id: Any = None,
        document_id: Any = None,
        page_number: Any = None,
    ) -> list[Any]:
        return []

    async def get_document_table(self, company_id: Any, table_id: Any) -> Any:
        return None


class _Storage:
    async def generate_presigned_download_url(
        self, company_id: Any, key: Any, expires_in: Any = None, **kwargs: Any
    ) -> str:
        return f'https://example.invalid/{key}?expires={expires_in}'


class _Audit:
    async def record(self, **kwargs: Any) -> None:
        return None


def _locator(company_id: str, version_id: str, chunk_id: str) -> str:
    return mint_citation_locator(
        secret=SECRET,
        company_id=company_id,
        document_version_id=version_id,
        chunk_id=chunk_id,
        page_number=1,
    )


def _viewer(chunk_text: str = 'Revenue was 10m') -> SourceViewer:
    versions = {
        'v1': {
            'version_id': 'v1',
            'document_id': 'd1',
            'state': 'committed',
            'version': 3,
            'raw_object_key': 'raw/d1/v1.pdf',
        }
    }
    chunk = {
        'chunk_id': 'c1',
        'version_id': 'v1',
        'page_number': 1,
        'text': chunk_text,
        'is_active': True,
        'needs_review': False,
    }
    policy = {'viewer': {'finance': ['view']}}
    return SourceViewer(
        authorize_step=AuthorizeStep(permission_policy=policy),
        resolve_citation_step=ResolveCitationStep(signing_key=SECRET),
        resolve_version_step=ResolveVersionStep(
            document_repository=_DocRepo(versions), version_retention_days=365
        ),
        fetch_content_step=FetchContentStep(
            chunk_repository=_ChunkRepo([chunk]), table_repository=_TableRepo()
        ),
        fetch_original_step=FetchOriginalStep(object_storage=_Storage(), ttl_seconds=300),
        audit_step=AuditStep(audit_log=_Audit()),
    )


def test_v1_old_doc_returns_single_paragraph_block_no_legacy_fields() -> None:
    out = asyncio.run(
        _viewer().run(
            {
                'company_id': 'co1',
                'role': 'viewer',
                'access_scope': ['finance'],
                'document_id': 'd1',
                'citation_locator': _locator('co1', 'v1', 'c1'),
            }
        )
    )
    d = out.to_dict()
    assert d['schema_version'] == 1
    assert d['status'] == 'available'
    assert d['blocks'] == [
        {'block_type': 'paragraph', 'text': 'Revenue was 10m', 'start_char': 0, 'end_char': 15}
    ]
    assert d['tables'] == []
    assert d['page_number'] == 1
    assert d['page_count'] is None
    assert d['sheet_name'] is None
    for legacy in ('table', 'content_type', 'text'):
        assert legacy not in d
    for sensitive in ('company_id', 'user_id', 'role', 'trace_id'):
        assert sensitive not in d
