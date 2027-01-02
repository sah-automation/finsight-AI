"""Pure-domain chunk highlight span computation (Group 2)."""

from __future__ import annotations

import ast
import inspect
from dataclasses import replace
from pathlib import Path

from finsight.domain.services.chunk_highlight_service import ChunkHighlightService
from finsight.domain.value_objects.citation import Citation

SERVICE_PATH = (
    Path(__file__).resolve().parents[4]
    / 'src'
    / 'finsight'
    / 'domain'
    / 'services'
    / 'chunk_highlight_service.py'
)


def _candidate(chunk_id: str, text: str, **kwargs: object) -> dict[str, object]:
    return {'chunk_id': chunk_id, 'text': text, **kwargs}


def _citation(chunk_id: str) -> Citation:
    return Citation(document_id='doc-1', document_version='v1', chunk_id=chunk_id)


class TestChunkHighlightService:
    def setup_method(self) -> None:
        self.service = ChunkHighlightService()

    def test_span_from_first_answer_sentence_is_relative_to_chunk_body(self) -> None:
        body = '1. Terms\nPayment is due within 30 days of invoice.\n2. Pricing'
        answer = (
            'Payment is due within 30 days of invoice. '
            'The supplier also sets minimum order quantities.'
        )
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('chunk-1')],
            candidates=[_candidate('chunk-1', body)],
        )
        span = spans['chunk-1']
        assert body[span.start_char : span.end_char] == 'Payment is due within 30 days of invoice.'
        assert span.start_char == body.index('Payment is due')

    def test_header_prefixed_embedded_text_never_shifts_body_offsets(self) -> None:
        body = 'Steel rods are priced per ton.'
        header = 'Supply Agreement — 2. Pricing\n'
        answer = 'Steel rods are priced per ton.'
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('chunk-1')],
            candidates=[
                _candidate('chunk-1', header + body, context_header=header),
            ],
        )
        span = spans['chunk-1']
        assert body[span.start_char : span.end_char] == 'Steel rods are priced per ton.'
        assert span.start_char == 0

    def test_first_cited_sentence_from_child_chunk_falls_back_to_parent(self) -> None:
        parent_body = '2. Pricing\nSteel rods are priced per ton in USD.'
        child_body = 'Steel rods are priced per ton in USD.'
        answer = 'Steel rods are priced per ton in USD. Payment is net 30 days.'
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('parent-1')],
            candidates=[
                _candidate('parent-1', parent_body, is_parent=True),
                _candidate('child-1', child_body, parent_chunk_id='parent-1'),
            ],
        )
        span = spans['parent-1']
        assert (
            parent_body[span.start_char : span.end_char] == 'Steel rods are priced per ton in USD.'
        )

    def test_no_matching_sentence_has_no_fabricated_span(self) -> None:
        body = 'Payment is net 30 days.'
        answer = 'Total revenue reached 2.4 million.'
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('chunk-1')],
            candidates=[_candidate('chunk-1', body)],
        )
        assert spans == {}

    def test_paraphrased_answer_marks_the_relevant_sentence_not_a_common_phrase(self) -> None:
        body = (
            'Steel rods 10mm are priced at 120.00 USD per unit. '
            'Minimum order quantity is 100 units. '
            'Payment is net 30 days after delivery.'
        )
        answer = 'The minimum order for Steel rods 10mm is 100 units.'
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('chunk-1')],
            candidates=[_candidate('chunk-1', body)],
        )
        span = spans['chunk-1']
        assert body[span.start_char : span.end_char] == 'Minimum order quantity is 100 units.'

    def test_multiple_citations_use_their_own_first_matching_sentence(self) -> None:
        first = 'Steel rods are priced per ton.'
        second = 'Payment is net 30 days after delivery.'
        answer = 'Steel rods are priced per ton. Payment is net 30 days after delivery.'
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('c1'), _citation('c2')],
            candidates=[_candidate('c1', first), _candidate('c2', second)],
        )
        assert first[spans['c1'].start_char : spans['c1'].end_char] == first
        assert second[spans['c2'].start_char : spans['c2'].end_char] == second

    def test_offsets_are_utf16_code_units(self) -> None:
        body = 'Δμ Steel rods are priced per ton.'
        answer = 'Steel rods are priced per ton.'
        spans = self.service.compute(
            answer=answer,
            citations=[_citation('c1')],
            candidates=[_candidate('c1', body)],
        )
        span = spans['c1']
        prefix_utf16 = len('Δμ '.encode('utf-16-le')) // 2
        assert span.start_char == prefix_utf16

    def test_citation_value_object_with_locator_alias_is_supported(self) -> None:
        spans = self.service.compute(
            answer='Steel rods are priced per ton.',
            citations=[replace(_citation('c1'), citation_locator='old.token')],
            candidates=[_candidate('c1', 'Steel rods are priced per ton.')],
        )
        assert 'c1' in spans

    def test_domain_service_has_no_vendor_imports(self) -> None:
        tree = ast.parse(inspect.getsource(ChunkHighlightService))
        imports = [
            node.module or ''
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        ]
        assert all(
            mod.startswith(('collections', 'dataclasses', 're', 'typing', 'finsight.domain'))
            for mod in imports
        )
        source = SERVICE_PATH.read_text(encoding='utf-8')
        assert not any(vendor in source for vendor in ('boto3', 'litellm', 'openai', 'anthropic'))
