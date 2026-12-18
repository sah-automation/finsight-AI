"""Answer entity - a question answer that cannot exist without a citation."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from finsight.core.types import AnswerId, CompanyId, UserId
from finsight.domain.services.evidence_checker import is_citation_valid
from finsight.domain.value_objects.citation import Citation

from ._answer_block_type import BlockType
from .chart_block import ChartBlock
from .table_block import TableBlock
from .text_block import TextBlock


def _now() -> datetime:
    return datetime.now(UTC)


def _as_list(value: object) -> list[object]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _require_citations(value: object) -> list[Citation]:
    citations: list[Citation] = []
    for item in _as_list(value):
        if item is None:
            continue
        if not isinstance(item, Citation) or not is_citation_valid(item):
            raise ValueError('Answer requires at least one valid citation')
        citations.append(item)
    if not citations:
        raise ValueError('Answer requires at least one valid citation')
    return citations


def _citation_from_dict(value: Any) -> Citation:
    """Rebuild a Citation from its serialized dict form."""
    if isinstance(value, Citation):
        return value
    if isinstance(value, dict):
        fields = {key: val for key, val in value.items() if key in Citation.__dataclass_fields__}
        return Citation(**fields)
    return Citation(document_id=str(value), document_version='1')


def _block_from_dict(value: Any) -> AnswerBlock | None:
    """Rebuild an AnswerBlock from its serialized dict form."""
    if isinstance(value, (TextBlock, TableBlock, ChartBlock)):
        return value
    if not isinstance(value, dict):
        return None
    citations = [_citation_from_dict(c) for c in (value.get('citations') or [])]
    block_type = value.get('block_type')
    if block_type == 'table':
        return TableBlock(
            title=str(value.get('title', '')),
            headers=list(value.get('headers') or []),
            rows=[list(row) for row in (value.get('rows') or [])],
            units=value.get('units'),
            currency=value.get('currency'),
            period=value.get('period'),
            highlighted_row=value.get('highlighted_row'),
            citations=citations,
            source_table_id=value.get('source_table_id'),
        )
    if block_type == 'chart':
        return ChartBlock(
            chart_id=str(value.get('chart_id', '')),
            spec=dict(value.get('spec') or {}),
            series=list(value.get('series') or []),
            variance_rows=list(value.get('variance_rows') or []),
            export_metadata=value.get('export_metadata'),
            citations=citations,
        )
    return TextBlock(text=str(value.get('text', '')), citations=citations)


AnswerBlock = TextBlock | TableBlock | ChartBlock


class Answer:
    """A question answer with provenance through citations.

    ``Answer`` cannot be constructed without at least one valid citation.
    Supports structured answer blocks (TextBlock, TableBlock, ChartBlock)
    when the `question_flow.structured_blocks_enabled` config switch is on.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        positional = [
            'answer_id',
            'company_id',
            'question',
            'answer',
            'citations',
            'user_id',
            'model_id',
            'model',
            'model_name',
            'created_at',
            'updated_at',
        ]
        data: dict[str, object] = dict.fromkeys(positional)
        data['citations'] = None

        for index, value in enumerate(args):
            if index < len(positional):
                data[positional[index]] = value

        def coalesce(*names: str, default: object = None) -> object:
            for name in names:
                if name in kwargs and kwargs[name] is not None:
                    return kwargs[name]
            for name in names:
                if data.get(name) is not None:
                    return data.get(name)
            return default

        ident = coalesce('answer_id', 'id', 'answerId', 'answerID', default=None)
        if ident is None:
            ident = str(uuid4())
        company_id = coalesce('company_id', 'companyId', 'tenant_id', 'tenantId', default=None)
        question = coalesce('question', 'query', 'user_question', default=None)
        answer_text = coalesce(
            'answer',
            'answer_text',
            'text',
            'content',
            'response',
            default=None,
        )
        citations = coalesce(
            'citations',
            'citation',
            'citations_list',
            'sources',
            default=None,
        )
        user_id = coalesce('user_id', 'userId', 'author_id', default=None)
        model_id = coalesce('model_id', 'modelId', 'model', 'model_name', 'modelId', default=None)
        created_at = coalesce('created_at', 'createdAt', 'timestamp', default=None)
        updated_at = coalesce('updated_at', 'updatedAt', default=None)
        blocks = coalesce('blocks', 'answer_blocks', default=None)

        citations_list = _require_citations(citations)

        if created_at is None:
            created_at = _now()
        if updated_at is None:
            updated_at = created_at

        self.answer_id = AnswerId(str(ident))
        self.id = self.answer_id
        self.company_id = None if company_id is None else CompanyId(str(company_id))
        self.question = '' if question is None else str(question)
        self.answer = '' if answer_text is None else str(answer_text)
        self.answer_text = self.answer
        self.text = self.answer
        self.content = self.answer
        self.response = self.answer
        self.citations = citations_list
        self.citation = citations_list
        self.user_id = None if user_id is None else UserId(str(user_id))
        self.model_id = None if model_id is None else str(model_id)
        self.model = self.model_id
        self.model_name = self.model_id
        self.created_at = created_at
        self.updated_at = updated_at
        self.metadata = kwargs.get('metadata') if isinstance(kwargs.get('metadata'), dict) else {}
        # Structured answer blocks (when enabled via config switch)
        raw_blocks = _as_list(blocks) if blocks is not None else []
        self.blocks: list[AnswerBlock] = [
            b for b in raw_blocks if isinstance(b, (TextBlock, TableBlock, ChartBlock))
        ]
        # Keep any extras mirrored for compatibility.
        self.extras = {}
        for key, value in kwargs.items():
            if key not in {
                'answer_id',
                'id',
                'company_id',
                'question',
                'answer',
                'answer_text',
                'text',
                'content',
                'response',
                'citations',
                'citation',
                'user_id',
                'model_id',
                'model',
                'model_name',
                'created_at',
                'updated_at',
                'metadata',
                'blocks',
                'answer_blocks',
            }:
                self.extras[key] = value

    def __repr__(self) -> str:
        block_count = len(self.blocks)
        aid = self.answer_id
        cits = self.citations
        return f'Answer(answer_id={aid!r}, citations={cits!r}, blocks={block_count})'

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Answer:
        """Rebuild an Answer from its ``to_dict`` representation.

        Used by the answer cache to return an entity rather than a raw dict.
        """
        payload = dict(data)
        raw_blocks = payload.pop('blocks', None) or []
        blocks: list[AnswerBlock] = []
        for raw_block in raw_blocks:
            block = _block_from_dict(raw_block)
            if block is not None:
                blocks.append(block)
        citations = payload.pop('citations', None) or []
        parsed_citations = [
            c if isinstance(c, Citation) else _citation_from_dict(c) for c in citations
        ]
        return cls(blocks=blocks, citations=parsed_citations, **payload)

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable dict representation of the Answer."""
        return {
            'answer_id': str(self.answer_id),
            'company_id': str(self.company_id) if self.company_id else None,
            'question': self.question,
            'answer': self.answer,
            'answer_text': self.answer_text,
            'text': self.text,
            'content': self.content,
            'response': self.response,
            'citations': [
                c.to_dict() if hasattr(c, 'to_dict') else str(c) for c in (self.citations or [])
            ],
            'user_id': str(self.user_id) if self.user_id else None,
            'model_id': self.model_id,
            'model': self.model,
            'model_name': self.model_name,
            'created_at': self.created_at.isoformat()
            if hasattr(self.created_at, 'isoformat')
            else str(self.created_at),
            'updated_at': self.updated_at.isoformat()
            if hasattr(self.updated_at, 'isoformat')
            else str(self.updated_at),
            'metadata': self.metadata,
            'blocks': [b.to_dict() for b in self.blocks],
            'extras': self.extras,
        }


__all__ = ['Answer', 'AnswerBlock', 'BlockType', 'ChartBlock', 'TableBlock', 'TextBlock']
