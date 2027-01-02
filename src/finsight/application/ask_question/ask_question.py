# ruff: noqa: BLE001, S110, S112, PLR0911, PLR0912, PLR0915
"""Ask-question application flow (single test seam)."""

from __future__ import annotations

import inspect
import logging
import uuid
from typing import TYPE_CHECKING, Any

from finsight.application._step_span import run_traced_step
from finsight.application.ask_question.citation_relevance_floor import CitationRelevanceFloor
from finsight.application.ask_question.structured_answer_builder import structure_answer
from finsight.core.config import Config
from finsight.core.errors import PolicyBlocked
from finsight.core.logging import get_trace_id
from finsight.core.types import CompanyId, DocumentCategory, Role, UserId
from finsight.domain.entities.answer import Answer, AnswerBlock
from finsight.domain.entities.insufficient_data import InsufficientData as InsufficientDataResult
from finsight.domain.ports.answer_cache import AnswerCache
from finsight.domain.ports.chart_port import ChartPort
from finsight.domain.ports.document_table_port import DocumentTablePort
from finsight.domain.ports.embedding_provider import EmbeddingProvider
from finsight.domain.ports.hybrid_search import HybridSearch
from finsight.domain.ports.kpi_port import KpiPort
from finsight.domain.ports.llm_gateway import LLMGateway
from finsight.domain.ports.metric_repository import MetricRepository
from finsight.domain.ports.reranker import Reranker
from finsight.domain.ports.tracing_port import TracingPort
from finsight.domain.ports.waiting_line import WaitingLine
from finsight.domain.services.calculator import Calculator
from finsight.domain.services.chunk_highlight_service import ChunkHighlightService
from finsight.domain.services.citation_checker import CitationChecker
from finsight.domain.services.document_stamp import DocumentStamp
from finsight.domain.services.evidence_checker import EvidenceChecker
from finsight.domain.services.input_gate import InputGate
from finsight.domain.services.input_gate_result import InputGateResult
from finsight.domain.services.model_router import ModelRouter
from finsight.domain.services.output_gate import OutputGate, verify_blocks
from finsight.domain.services.output_gate import extract_numbers as _extract_numbers
from finsight.domain.services.table_highlight_service import TableHighlightService
from finsight.domain.value_objects.citation import Citation as _CitationVO

from ._structured_prompt import STRUCTURED_SYSTEM_PROMPT, block_summaries, context_messages
from .models import UnavailableResult

if TYPE_CHECKING:
    from collections.abc import Sequence

_LOGGER = logging.getLogger(__name__)


def _text(value: Any) -> str:
    return '' if value is None else str(value)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _first(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict):
            if name in obj and obj.get(name) is not None:
                return obj.get(name)
        elif obj is not None and hasattr(obj, name):
            value = getattr(obj, name, None)
            if value is not None:
                return value
    return default


class AskQuestion:
    """Orchestrate the ask-question flow through injected ports."""

    __slots__ = (
        '_cache',
        '_calculator',
        '_chart_port',
        '_chunk_highlight',
        '_citation_checker',
        '_citation_floor',
        '_config',
        '_embedding',
        '_evidence_checker',
        '_input_gate',
        '_kpi_port',
        '_llm',
        '_metrics',
        '_model_router',
        '_output_verifier',
        '_reranker',
        '_search',
        '_signing_key',
        '_table_highlight',
        '_table_port',
        '_tracing',
        '_waiting',
        'parallel_steps',
    )

    def __init__(
        self,
        *,
        config: Config,
        llm_gateway: LLMGateway,
        embedding_provider: EmbeddingProvider,
        hybrid_search: HybridSearch,
        reranker: Reranker,
        metric_repository: MetricRepository,
        answer_cache: AnswerCache,
        waiting_line: WaitingLine,
        tracing: TracingPort,
        signing_key: str,
        input_gate: InputGate | None = None,
        kpi_port: KpiPort | None = None,
        chart_port: ChartPort | None = None,
        table_port: DocumentTablePort | None = None,
    ) -> None:
        if not signing_key:
            raise ValueError('signing_key must be configured')
        self._config = config
        self._llm = llm_gateway
        self._embedding = embedding_provider
        self._search = hybrid_search
        self._reranker = reranker
        self._metrics = metric_repository
        self._cache = answer_cache
        self._waiting = waiting_line
        self._tracing = tracing
        self._signing_key = signing_key
        self._kpi_port = kpi_port
        self._chart_port = chart_port
        self._table_port = table_port

        self._input_gate = input_gate or InputGate(config=config)
        self._evidence_checker = EvidenceChecker(config=config)
        self._model_router = ModelRouter(config=config)
        self._calculator = Calculator()
        self._citation_checker = CitationChecker(require_version=True)
        self._citation_floor = CitationRelevanceFloor(config=config)
        self._output_verifier = OutputGate(config=config)
        self._chunk_highlight = ChunkHighlightService()
        self._table_highlight = TableHighlightService()

        self.parallel_steps = bool(config.switches.parallel_steps)

    # ------------------------------------------------------------------
    # Entry points
    # ------------------------------------------------------------------
    async def run(self, request_context: Any, question: Any = None) -> Any:
        parsed = self._parse_request(request_context, question)
        return await self._execute(**parsed)

    def _parse_request(self, ctx: Any, question: Any) -> dict[str, Any]:
        merged = self._normalise(ctx, question)
        company_id = _first(merged, 'company_id', 'companyId', 'company', 'tenant_id')
        if company_id is None and ctx is not None:
            company_id = _first(ctx, 'company_id', 'companyId', 'company', 'tenant_id')
        if company_id is None:
            raise ValueError('company_id is required.')
        company_id = CompanyId(str(company_id).strip())

        q = merged.get('question')
        if q is None and ctx is not None:
            q = _first(ctx, 'question', 'query', 'q')
        if q is None:
            q = question
        question_text = str(q) if q is not None else ''
        role = merged.get('role')
        if role is None and ctx is not None:
            role = _first(ctx, 'role', 'user_role')
        if role is None:
            role = Role.EXECUTIVE_LEADERSHIP
        if isinstance(role, str):
            try:
                role = Role(role)
            except Exception:
                role = Role.EXECUTIVE_LEADERSHIP
        access_scope = merged.get('access_scope')
        if access_scope is None and ctx is not None:
            access_scope = _first(ctx, 'access_scope', 'accessScope', 'scope', 'access')
        if access_scope is None:
            # An omitted scope is resolved from the role rather than deny-all.
            role_text = getattr(role, 'value', role)
            if str(role_text) == str(Role.COMPANY_ADMIN.value):
                access_scope = []
            else:
                access_scope = list(DocumentCategory)
        user_id = merged.get('user_id')
        if user_id is None and ctx is not None:
            user_id = _first(ctx, 'user_id', 'userId', 'user')
        document_stamp = merged.get('document_stamp')
        if document_stamp is None and ctx is not None:
            document_stamp = _first(ctx, 'document_stamp', 'documentStamp', 'stamp')

        return {
            'company_id': company_id,
            'question': question_text,
            'role': role,
            'access_scope': access_scope,
            'user_id': user_id,
            'document_stamp': document_stamp,
            'request_context': ctx,
        }

    async def stream(self, request_context: Any, question: Any = None) -> Any:
        result = self.run(request_context, question)
        if inspect.isawaitable(result):
            val = await result
            yield val
            return
        yield result

    # ------------------------------------------------------------------
    async def _execute(
        self,
        *,
        company_id: CompanyId,
        question: str,
        role: Any,
        access_scope: Any,
        user_id: Any,
        document_stamp: Any,
        request_context: Any,
    ) -> Any:
        normalized = await self._input_gate_step(question, company_id)
        cached = await self._cache_step(company_id, normalized, role, access_scope, document_stamp)
        if cached is not None:
            return cached
        stamp = document_stamp
        if stamp is None:
            stamp = self._make_stamp(company_id)

        company = company_id

        async def heavy() -> Any:
            return await self._heavy(
                company_id=company,
                question=normalized,
                role=role,
                access_scope=access_scope,
                user_id=user_id,
                stamp=stamp,
            )

        try:
            result = await self._waiting.run(company_id, heavy)
            if isinstance(result, Exception):
                raise result  # noqa: TRY301
            return result
        except PolicyBlocked:
            raise
        except Exception:
            return await heavy()

    async def _input_gate_step(self, question: str, company_id: Any) -> str:
        async def _check() -> InputGateResult:
            return self._input_gate.check(question, company_id=company_id)

        gate_result: InputGateResult
        gate_result = await run_traced_step(self._tracing, company_id, 'input_gate', _check)
        if isinstance(gate_result, InputGateResult):
            allowed = gate_result.allowed
            normalized = gate_result.normalized_question or gate_result.question or question
        else:
            allowed = getattr(gate_result, 'allowed', None)
            if allowed is None:
                allowed = getattr(gate_result, 'is_allowed', True)
            normalized = (
                getattr(gate_result, 'normalized_question', None)
                or getattr(gate_result, 'question', None)
                or question
            )
        if not allowed:
            reason = getattr(gate_result, 'reason', None) or 'input_blocked'
            raise PolicyBlocked(str(reason))
        return str(normalized).strip() or question

    async def _cache_step(
        self,
        company_id: CompanyId,
        question: str,
        role: Any,
        access_scope: Any,
        document_stamp: Any,
    ) -> Any:
        cache_enabled = bool(getattr(self._config.switches, 'answer_cache_enabled', True))
        stamp = document_stamp
        if stamp is None:
            stamp = self._make_stamp(company_id)
        if not cache_enabled:
            return None
        try:
            cached = await self._cache.get(
                company_id,
                role=role,
                access_scope=access_scope,
                question=question,
                document_stamp=stamp,
            )
        except TypeError:
            try:
                cached = await self._cache.get(
                    company_id,
                    key=None,
                    role=role,
                    access_scope=access_scope,
                    question=question,
                    document_stamp=stamp,
                )
            except Exception:
                cached = None
        except Exception:
            cached = None
        return cached

    async def _heavy(
        self,
        *,
        company_id: CompanyId,
        question: str,
        role: Any,
        access_scope: Any,
        user_id: Any,
        stamp: Any,
    ) -> Any:
        async def _waiting() -> Any:
            understand_result = self._understand(question)
            calc_intent = False
            if isinstance(understand_result, dict):
                calc_intent = bool(
                    understand_result.get('calculation_intent')
                    or understand_result.get('calculation')
                    or understand_result.get('requires_calculation')
                )
            embedding = await self._embed(company_id, question)
            return understand_result, calc_intent, embedding

        _understand_result, calc_intent, embedding = await run_traced_step(
            self._tracing, company_id, 'waiting_line', _waiting
        )

        async def _calculation() -> Any:
            metrics_list: list[Any] = []
            try:
                metrics_list = await self._metrics.list_metrics(company_id) or []
            except TypeError:
                try:
                    metrics_list = await self._metrics.list_metrics(company_id=company_id) or []
                except Exception:
                    metrics_list = []
            except Exception:
                metrics_list = []
            calculated_numbers: list[Any] = []
            calc_result = None
            try:
                calc_result = self._calculator.calculate(
                    metrics=metrics_list, operation='sum', company_id=company_id
                )
            except Exception:
                calc_result = None
            if calc_result is not None:
                vals = getattr(calc_result, 'values', None)
                if vals is not None:
                    calculated_numbers.extend(list(vals))
                val = getattr(calc_result, 'value', None)
                if val is not None:
                    calculated_numbers.append(val)
            return metrics_list, calculated_numbers

        _metrics_list, calculated_numbers = await run_traced_step(
            self._tracing, company_id, 'calculation', _calculation
        )

        async def _search() -> Any:
            candidates: list[Any] = []
            try:
                candidates = (
                    await self._search.search(
                        company_id,
                        query=question,
                        embedding=embedding,
                        access_scope=access_scope,
                        role=role,
                    )
                    or []
                )
            except TypeError:
                try:
                    candidates = (
                        await self._search.search(company_id, question, embedding=embedding) or []
                    )
                except Exception:
                    candidates = []
            except Exception:
                candidates = []
            return _as_list(candidates)

        raw_candidates = await run_traced_step(self._tracing, company_id, 'search', _search)
        candidates = raw_candidates
        if candidates and isinstance(candidates[0], dict) and 'results' in candidates[0]:
            candidates = _as_list(candidates[0].get('results'))
        if candidates and hasattr(candidates[0], 'results'):
            try:
                candidates = _as_list(candidates[0].results)
            except Exception:
                pass

        async def _rerank() -> Any:
            reranker_available = True
            reranked = candidates
            try:
                reranked = (
                    await self._reranker.rerank(company_id, query=question, candidates=candidates)
                    or candidates
                )
                reranked = _as_list(reranked)
            except Exception:
                reranked = candidates
                reranker_available = False
            if not reranked:
                reranked = candidates
            return reranked, reranker_available

        reranked, reranker_available = await run_traced_step(
            self._tracing, company_id, 'rerank', _rerank
        )

        async def _evidence() -> Any:
            evidence = None
            try:
                evidence = self._evidence_checker.check(
                    reranked, reranker_available=reranker_available
                )
            except Exception:
                evidence = None
            return evidence

        evidence = await run_traced_step(self._tracing, company_id, 'evidence', _evidence)
        sufficient = True
        if evidence is not None:
            sufficient_val = getattr(evidence, 'sufficient', None)
            if sufficient_val is None:
                sufficient_val = getattr(evidence, 'has_evidence', True)
            sufficient = bool(sufficient_val)
        if not sufficient:
            return InsufficientDataResult(
                reason=getattr(evidence, 'reason', None) or 'insufficient data',
                company_id=company_id,
                question=question,
            )

        async def _citation_floor() -> tuple[list[Any], int]:
            return self._citation_floor.apply(reranked, reranker_available=reranker_available)

        filtered_candidates, _ = await run_traced_step(
            self._tracing,
            company_id,
            'citation_relevance_floor',
            _citation_floor,
            attributes=lambda result: {
                'candidates_dropped_below_floor': result[1],
            },
        )

        # Build structured answer blocks if enabled
        blocks: list[AnswerBlock] = []
        question_flow = getattr(self._config, 'question_flow', None)
        structured_enabled = bool(
            getattr(question_flow, 'structured_blocks_enabled', False) if question_flow else False
        )
        if structured_enabled and self._kpi_port and self._chart_port and self._table_port:
            try:
                citations_for_blocks = self._build_citations(filtered_candidates)
                blocks = await structure_answer(
                    config=self._config,
                    company_id=company_id,
                    question=question,
                    understand_result=_understand_result
                    if isinstance(_understand_result, dict)
                    else {},
                    citations=citations_for_blocks,
                    candidates=reranked,
                    kpi_port=self._kpi_port,
                    chart_port=self._chart_port,
                    table_port=self._table_port,
                    tracing=self._tracing,
                )
            except Exception as exc:
                _LOGGER.warning('Failed to build structured answer blocks: %s', exc)
                blocks = []

        # Model routing.
        route_input_size = len(question) + sum(len(_text(x)) for x in candidates[:5])
        route = None
        try:
            route = self._model_router(
                route_input_size, calculation_intent=calc_intent, has_calculation=calc_intent
            )
        except Exception:
            route = None
        if route is None:
            model_id = None
        else:
            model_id = (
                getattr(route, 'model', None)
                or getattr(route, 'model_id', None)
                or getattr(route, 'selected_model', None)
            )
            if isinstance(route, dict):
                model_id = model_id or route.get('model') or route.get('model_id')

        async def _model_generation() -> Any:
            # Build messages with block summaries if structured blocks are enabled
            if blocks:
                messages = self._build_structured_messages(question, blocks, candidates=reranked)
            else:
                messages = self._build_messages(question, candidates=reranked)
            chain = route.tier if route is not None else None
            llm_result = None
            try:
                llm_result = await self._llm.complete(
                    company_id,
                    messages=messages,
                    prompt=question,
                    question=question,
                    chain=chain,
                )
            except TypeError:
                try:
                    llm_result = await self._llm.complete(company_id, messages)
                except Exception:
                    llm_result = None
            except Exception:
                llm_result = None
            return messages, llm_result

        _messages, llm_result = await run_traced_step(
            self._tracing, company_id, 'model_generation', _model_generation
        )
        if llm_result is None:
            return UnavailableResult(company_id=company_id, question=question)

        if inspect.isasyncgen(llm_result):
            parts: list[str] = []
            model_name = model_id
            async for chunk in llm_result:
                piece = (
                    getattr(chunk, 'content', None) or getattr(chunk, 'text', None) or str(chunk)
                )
                parts.append(str(piece))
                model_name = getattr(chunk, 'model', None) or getattr(
                    chunk, 'model_name', model_name
                )
            text = ''.join(parts)
            final_model = model_name
        else:
            text = _first(llm_result, 'content', 'text', 'answer', 'response', 'completion')
            if text is None:
                text = str(llm_result)
            text = _text(text)
            final_model = _first(llm_result, 'model', 'model_id', 'model_name', 'name') or model_id

        text = str(text).strip()
        if not text:
            return UnavailableResult(company_id=company_id, question=question)

        citations = self._build_citations(filtered_candidates)
        if not citations:
            return InsufficientDataResult(
                reason='no_citations', company_id=company_id, question=question
            )

        # Apply chunk and table highlight locations when the switch is enabled
        if bool(getattr(self._config.switches, 'chunk_highlight', 'off') == 'on'):
            citations = self._apply_chunk_highlights(text, citations, filtered_candidates)
            citations = await self._apply_table_highlights(
                text, citations, filtered_candidates, company_id
            )

        # Output gate validation
        if blocks:
            # Validate structured blocks
            async def _output_gate() -> Any:
                cited_chunk_numbers = self._extract_cited_chunk_numbers(
                    filtered_candidates, citations
                )
                return verify_blocks(
                    blocks=blocks,
                    calculated_results=calculated_numbers,
                    cited_chunk_numbers=cited_chunk_numbers,
                    config=self._config,
                )
        else:
            # Legacy text-only validation
            async def _output_gate() -> Any:
                cited_chunk_numbers = self._extract_cited_chunk_numbers(
                    filtered_candidates, citations
                )
                return self._output_verifier.check(
                    answer=text,
                    citations=citations,
                    calculated_results=calculated_numbers,
                    cited_chunk_numbers=cited_chunk_numbers,
                )

        verification = await run_traced_step(self._tracing, company_id, 'output_gate', _output_gate)
        if not verification.passed:
            return InsufficientDataResult(
                reason=getattr(verification, 'reason', None) or 'output_check_failed',
                company_id=company_id,
                question=question,
            )

        final_model_text = _text(final_model)
        # Update the first text block with the LLM-generated text
        if blocks:
            for block in blocks:
                if getattr(block, 'block_type', None) == 'text':
                    # Create a new TextBlock with the LLM text (dataclass is frozen)
                    from finsight.domain.entities.answer import TextBlock

                    blocks = [
                        TextBlock(text=text, citations=getattr(block, 'citations', []))
                        if getattr(b, 'block_type', None) == 'text'
                        else b
                        for b in blocks
                    ]
                    break

        answer = Answer(
            company_id=company_id,
            question=question,
            answer=text,
            answer_text=text,
            text=text,
            citations=citations,
            model_id=final_model_text,
            model=final_model_text,
            model_name=final_model_text,
            user_id=None if user_id is None else UserId(str(user_id)),
            blocks=blocks,
        )
        try:
            answer.numbers = list(calculated_numbers)  # type: ignore[attr-defined]
            answer.insufficient_data = False  # type: ignore[attr-defined]
            answer.access_denied = False  # type: ignore[attr-defined]
        except Exception:
            pass
        cache_enabled = bool(getattr(self._config.switches, 'answer_cache_enabled', True))
        should_cache = (
            cache_enabled and text and final_model_text.lower() not in ('unavailable', '')
        )
        if should_cache:
            try:
                await self._cache.set(
                    company_id,
                    answer,
                    role=role,
                    access_scope=access_scope,
                    question=question,
                    document_stamp=stamp,
                    ttl_seconds=self._cache_ttl(),
                )
            except Exception:
                pass
        resolved_thread_id = str(uuid.uuid4())
        try:
            answer.thread_id = resolved_thread_id  # type: ignore[attr-defined]
        except Exception:
            pass
        try:
            answer.extras['thread_id'] = resolved_thread_id
        except Exception:
            pass
        return answer

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _normalise(self, ctx: Any, question: Any) -> dict[str, Any]:
        merged: dict[str, Any] = {}
        if ctx is not None:
            if isinstance(ctx, dict):
                merged.update(ctx)
            else:
                for name in (
                    'company_id',
                    'companyId',
                    'company',
                    'tenant_id',
                    'tenantId',
                    'tenant',
                    'question',
                    'query',
                    'q',
                    'text',
                    'role',
                    'user_role',
                    'access_scope',
                    'accessScope',
                    'scope',
                    'access',
                    'user_id',
                    'userId',
                    'user',
                    'document_stamp',
                    'documentStamp',
                    'stamp',
                ):
                    value = getattr(ctx, name, None)
                    if value is not None:
                        merged[name] = value
                inner = getattr(ctx, 'request_context', None)
                if isinstance(inner, dict):
                    merged.update(inner)
        if not isinstance(merged, dict):
            merged = {}
        if question is not None:
            merged.setdefault('question', question)
        return merged

    def _make_stamp(self, company_id: Any) -> Any:
        try:
            return DocumentStamp.initial(company_id)
        except Exception:
            return f'doc-stamp:{company_id}'

    def _understand(self, question: str) -> dict[str, Any]:
        record: dict[str, Any] = {
            'company_id': '',
            'period': None,
            'metric': None,
            'question_type': 'general',
            'complexity': 'simple',
            'calculation_intent': False,
            'calculation_expressions': [],
        }
        q = question.lower()
        if any(
            k in q for k in ('sum', 'total', 'average', 'margin', 'ratio', 'calculate', 'variance')
        ):
            record['calculation_intent'] = True
            record['question_type'] = 'calculation'
            record['complexity'] = 'complex'
        return record

    async def _embed(self, company_id: Any, question: str) -> Any:
        def _log_degradation(exc: Exception) -> None:
            _LOGGER.warning(
                'embedding unavailable; degrading to keyword-only search',
                exc_info=exc,
                extra={'trace_id': get_trace_id()},
            )

        try:
            return await self._embedding.embed(company_id, text=question)
        except TypeError:
            try:
                return await self._embedding.embed(company_id, question)
            except Exception as exc:
                _log_degradation(exc)
                return None
        except Exception as exc:
            _log_degradation(exc)
            return None

    def _build_messages(
        self, question: str, *, candidates: list[Any] | None = None
    ) -> list[dict[str, str]]:
        context_lines: list[str] = []
        for index, item in enumerate((candidates or [])[:10], start=1):
            text = self._chunk_text(item).strip()
            if not text:
                continue
            page = _first(item, 'page_number', 'page', default=None)
            label = f'[{index}]'
            if page is not None and str(page).strip():
                label = f'{label} (page {page})'
            context_lines.append(f'{label}\n{text}')

        messages: list[dict[str, str]] = [
            {
                'role': 'system',
                'content': (
                    'Answer only from provided data. Cite sources. '
                    'Do not include citation markers like [1], URLs, document IDs, or a sources list; '
                    'the UI renders sources separately. '
                    'Never compute numbers; repeat computed results exactly as given.'
                ),
            },
        ]
        if context_lines:
            messages.append(
                {'role': 'user', 'content': 'Context excerpts:\n\n' + '\n\n'.join(context_lines)}
            )
        messages.append({'role': 'user', 'content': question})
        return messages

    def _build_structured_messages(
        self, question: str, blocks: list[AnswerBlock], *, candidates: list[Any] | None = None
    ) -> list[dict[str, str]]:
        """Build messages for structured answer generation."""
        messages: list[dict[str, str]] = [{'role': 'system', 'content': STRUCTURED_SYSTEM_PROMPT}]
        summaries = block_summaries(blocks)
        if summaries:
            messages.append(
                {
                    'role': 'user',
                    'content': 'Structured data blocks:\n\n' + '\n\n'.join(summaries),
                }
            )
        messages.extend(context_messages(candidates or [], self._chunk_text))
        messages.append({'role': 'user', 'content': question})
        return messages

    def _build_citations(self, candidates: list[Any]) -> list[Any]:
        from dataclasses import replace

        secret = self._signing_key

        def _mint_locator(cit: Any) -> Any:
            if secret is None:
                return None
            try:
                from finsight.core.security.citation_locator import mint_citation_locator as _mint

                chunk_id = getattr(cit, 'chunk_id', None)
                table_id = getattr(cit, 'table_id', None)
                if table_id is not None:
                    ref_id = table_id
                    ref_type = 'table'
                else:
                    ref_id = chunk_id
                    ref_type = 'chunk'
                if getattr(cit, 'document_version', None) is None:
                    return None

                # Table locators use s/e for row/column indices, not char offsets.
                if ref_type == 'table':
                    char_start = None
                    char_end = None
                else:
                    char_start = getattr(cit, 'start_char', None)
                    char_end = getattr(cit, 'end_char', None)

                return _mint(
                    secret,
                    document_id=getattr(cit, 'document_id', None),
                    document_version=getattr(cit, 'document_version', None),
                    chunk_id=ref_id,
                    type=ref_type,
                    page_number=getattr(cit, 'page_number', None),
                    char_start=char_start,
                    char_end=char_end,
                )
            except Exception:
                return None

        result: list[Any] = []
        for item in (candidates or [])[:5]:
            if isinstance(item, _CitationVO):
                if getattr(item, 'document_version', None) is None:
                    continue
                locator = _mint_locator(item)
                if locator is not None:
                    updated_item = replace(item, citation_locator=locator)
                else:
                    updated_item = item
                result.append(updated_item)
                continue
            doc = _first(item, 'document_id', 'documentId', 'doc_id', 'document', 'id')
            if doc is None and isinstance(item, dict):
                doc = item.get('document_id')
            if doc is None:
                doc = 'unknown'
            version = _first(
                item, 'document_version', 'version', 'version_id', 'document_version_id'
            )
            title = _first(item, 'document_title', 'title', 'name')
            chunk = _first(item, 'chunk_id', 'chunk', 'chunkId')
            table = _first(item, 'table_id', 'table')
            page = _first(item, 'page_number', 'page')
            start = _first(item, 'start_char', 'char_start')
            end = _first(item, 'end_char', 'char_end')
            try:
                cit = _CitationVO(
                    document_id=str(doc),
                    document_version=None if version is None else str(version),
                    document_title=title,
                    chunk_id=None if chunk is None else str(chunk),
                    table_id=None if table is None else str(table),
                    page_number=None if page is None else int(page),
                    start_char=None if start is None else int(start),
                    end_char=None if end is None else int(end),
                )
            except Exception:
                cit = _CitationVO(document_id=str(doc), document_version=version)
            if cit.document_version is None:
                continue
            locator = _mint_locator(cit)
            if locator is not None:
                cit = replace(cit, citation_locator=locator)
            validity = self._citation_checker.is_valid(cit)
            if isinstance(validity, bool) and not validity:
                continue
            result.append(cit)

        deduped: list[Any] = []
        seen: set[tuple[str, str, str]] = set()
        for c in result:
            key = (
                str(getattr(c, 'document_id', '')),
                str(getattr(c, 'document_version', '')),
                str(getattr(c, 'chunk_id', '')),
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(c)
        return deduped

    def _apply_chunk_highlights(
        self, answer: str, citations: list[Any], candidates: list[Any]
    ) -> list[Any]:
        """Compute body-relative spans and remint citation locators for chunk citations."""
        from dataclasses import replace

        try:
            spans = self._chunk_highlight.compute(
                answer=answer,
                citations=citations,
                candidates=candidates,
            )
        except Exception:
            return citations

        secret = self._signing_key
        if secret is None:
            return citations

        updated: list[Any] = []
        for cit in citations:
            chunk_id = getattr(cit, 'chunk_id', None)
            table_id = getattr(cit, 'table_id', None)
            if table_id is not None or chunk_id is None:
                updated.append(cit)
                continue
            span = spans.get(chunk_id)
            if span is None:
                updated.append(cit)
                continue
            locator = self._remint_locator(
                secret=secret,
                citation=cit,
                ref_id=chunk_id,
                ref_type='chunk_span',
                char_start=span.start_char,
                char_end=span.end_char,
            )
            if locator is None:
                updated.append(cit)
                continue
            updated.append(replace(cit, citation_locator=locator))
        return updated

    async def _apply_table_highlights(
        self,
        answer: str,
        citations: list[Any],
        candidates: list[Any],
        company_id: CompanyId,
    ) -> list[Any]:
        """Remint table citation locators with a confident row/cell index."""
        from dataclasses import replace

        secret = self._signing_key
        if secret is None:
            return citations

        # First, try to get tables from candidates (inline data from search).
        tables = self._index_candidate_tables(candidates)

        # If no tables in candidates, fetch from document table port.
        if not tables and self._table_port is not None:
            table_ids = [
                str(getattr(cit, 'table_id', ''))
                for cit in citations
                if getattr(cit, 'table_id', None) is not None
            ]
            if table_ids:
                document_tables = await self._table_port.list_tables_for_citation(
                    company_id, table_ids
                )
                for dt in document_tables:
                    tables[str(dt.table_id)] = {
                        'headers': dt.headers,
                        'rows': dt.rows,
                    }

        if not tables:
            return citations

        updated: list[Any] = []
        for cit in citations:
            table_id = getattr(cit, 'table_id', None)
            if table_id is None:
                updated.append(cit)
                continue
            table = tables.get(str(table_id))
            match = (
                self._table_highlight.compute(
                    answer=answer,
                    headers=table.get('headers', []),
                    rows=table.get('rows', []),
                )
                if table is not None
                else None
            )
            if match is None:
                updated.append(cit)
                continue
            row_index, col_index = match
            locator = self._remint_locator(
                secret=secret,
                citation=cit,
                ref_id=str(table_id),
                ref_type='table',
                char_start=row_index,
                char_end=col_index,
            )
            if locator is None:
                updated.append(cit)
                continue
            updated.append(replace(cit, citation_locator=locator))
        return updated

    def _remint_locator(
        self,
        *,
        secret: str,
        citation: Any,
        ref_id: str,
        ref_type: str,
        char_start: int | None,
        char_end: int | None,
    ) -> str | None:
        """Remint a citation locator with new character offsets."""
        try:
            from finsight.core.security.citation_locator import mint_citation_locator as _mint

            locator: str | None = _mint(
                secret,
                document_id=getattr(citation, 'document_id', None),
                document_version=getattr(citation, 'document_version', None),
                chunk_id=ref_id,
                type=ref_type,
                page_number=getattr(citation, 'page_number', None),
                char_start=char_start,
                char_end=char_end,
            )
            return locator
        except Exception as exc:
            _LOGGER.warning(
                'Failed to mint citation locator',
                exc_info=exc,
                extra={'trace_id': get_trace_id()},
            )
            return None

    def _index_candidate_tables(self, candidates: Sequence[Any]) -> dict[str, dict[str, Any]]:
        """Index headers and rows embedded in candidates by their table id."""
        tables: dict[str, dict[str, Any]] = {}
        for candidate in candidates or []:
            table_id = _first(candidate, 'table_id', 'table')
            metadata = _first(candidate, 'metadata')
            if table_id is None and metadata is not None:
                table_id = _first(metadata, 'table_id', 'table')
            if table_id is None:
                continue
            table = self._candidate_table_data(candidate) or self._candidate_table_data(metadata)
            if table is not None:
                tables[str(table_id)] = table
        return tables

    @staticmethod
    def _candidate_table_data(source: Any) -> dict[str, Any] | None:
        if source is None:
            return None
        for container in (
            source,
            _first(source, 'payload', 'data', 'structured', 'json', 'table_data'),
        ):
            if container is None:
                continue
            headers = _first(container, 'headers', 'header', 'columns')
            rows = _first(container, 'rows')
            if (
                (headers or rows)
                and isinstance(headers, (list, tuple))
                and isinstance(rows, (list, tuple))
            ):
                return {'headers': headers, 'rows': rows}
        return None

    _CHUNK_TEXT_KEYS = (
        'text',
        'content',
        'chunk_text',
        'page_content',
        'text_content',
        'chunk',
        'snippet',
        'body',
        'passage',
        'page_text',
        'context_header',
    )

    def _chunk_text(self, candidate: Any) -> str:
        if candidate is None:
            return ''
        if isinstance(candidate, str):
            return candidate
        if isinstance(candidate, dict):
            for key in self._CHUNK_TEXT_KEYS:
                value = candidate.get(key)
                if value is not None and str(value).strip():
                    return str(value)
        for key in self._CHUNK_TEXT_KEYS:
            value = getattr(candidate, key, None)
            if value is not None and str(value).strip():
                return str(value)
        return ''

    def _candidate_key(self, candidate: Any) -> tuple[str, str, str]:
        document_id = _first(
            candidate, 'document_id', 'documentId', 'doc_id', 'document', 'id', default=None
        )
        if document_id is None:
            document_id = ''
        version = _first(
            candidate,
            'document_version',
            'version',
            'version_id',
            'document_version_id',
            default=None,
        )
        if version is None:
            version = ''
        chunk_id = _first(
            candidate, 'chunk_id', 'chunk', 'chunkId', 'table_id', 'table', default=None
        )
        if chunk_id is None:
            chunk_id = ''
        return (str(document_id), str(version), str(chunk_id))

    def _citation_key(self, citation: Any) -> tuple[str, str, str]:
        document_id = getattr(citation, 'document_id', None)
        if document_id is None:
            document_id = _first(citation, 'document_id', default=None)
        if document_id is None:
            document_id = ''
        version = getattr(citation, 'document_version', None)
        if version is None:
            version = getattr(citation, 'version', None)
        if version is None:
            version = getattr(citation, 'document_version_id', None)
        if version is None:
            version = getattr(citation, 'version_id', None)
        if version is None:
            version = _first(citation, 'document_version', default=None)
        if version is None:
            version = ''
        chunk_id = getattr(citation, 'chunk_id', None)
        if chunk_id is None:
            chunk_id = getattr(citation, 'chunk', None)
        if chunk_id is None:
            chunk_id = _first(citation, 'chunk_id', default=None)
        if chunk_id is None:
            chunk_id = ''
        return (str(document_id), str(version), str(chunk_id))

    def _extract_cited_chunk_numbers(self, candidates: Any, citations: Any) -> list[Any]:
        candidate_list = list(candidates or [])
        citation_list = list(citations or [])
        cited_keys = {self._citation_key(cit) for cit in citation_list}
        numbers: list[Any] = []
        only_empty_keys = bool(cited_keys) and cited_keys == {('', '', '')}
        for index, candidate in enumerate(candidate_list):
            if only_empty_keys:
                if index >= len(citation_list):
                    continue
            elif cited_keys and self._candidate_key(candidate) not in cited_keys:
                continue
            numbers.extend(_extract_numbers(self._chunk_text(candidate)))
        # Fall back to positional alignment when identifiers are missing.
        if not numbers and citation_list:
            for candidate in candidate_list[: len(citation_list)]:
                numbers.extend(_extract_numbers(self._chunk_text(candidate)))
        return numbers

    def _cache_ttl(self) -> int:
        if hasattr(self._cache, 'ttl_seconds'):
            return int(self._cache.ttl_seconds)
        return 3600


# None alias surface left behind.
__all__ = ['AskQuestion']
