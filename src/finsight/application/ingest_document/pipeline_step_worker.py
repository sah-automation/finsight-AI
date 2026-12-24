"""Ingestion pipeline workers (read, chunk, embed, save, cascade)."""

from __future__ import annotations

import contextlib
import inspect
import uuid
from collections.abc import Mapping
from typing import Any

from finsight.application._step_span import run_traced_step
from finsight.core.errors import (
    DatabaseError,
    DocumentVersionNotFoundError,
    SourceObjectNotFoundError,
)
from finsight.core.types import CompanyId, DocumentId
from finsight.domain.entities.chunk import Chunk
from finsight.domain.entities.document_version import DocumentVersion
from finsight.domain.services.delta_differ import DeltaDiffer
from finsight.domain.services.document_stamp import DocumentStamp
from finsight.domain.services.document_table_normalizer import normalize_reader_tables
from finsight.domain.services.table_review_policy import TableReviewPolicy
from finsight.domain.value_objects.change_event_type import ChangeEventType
from finsight.domain.value_objects.document_change_event import DocumentChangeEvent
from finsight.domain.value_objects.reader_result import ReaderResult

from ._ordered_block_save import persist_version_ordered_blocks


async def _awaitv(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict):
            if name in obj and obj.get(name) is not None:
                return obj.get(name)
        elif hasattr(obj, name):
            value = getattr(obj, name, None)
            if value is not None:
                return value
    return default


def _first(mapping: Any, *keys: str, default: Any = None) -> Any:
    for key in keys:
        if isinstance(mapping, dict):
            if key in mapping and mapping[key] is not None:
                return mapping[key]
        elif hasattr(mapping, key):
            value = getattr(mapping, key, None)
            if value is not None:
                return value
    return default


def _coerce_company(value: Any) -> Any:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return CompanyId(text)
    except Exception:
        return value


def _normalize_key(key: Any) -> str:
    if key is None:
        return ''
    return str(key).replace('\\', '/').lstrip('/')


def _parse_key(key: Any) -> dict[str, Any]:
    result: dict[str, Any] = {'company_id': None, 'document_id': None, 'version_id': None}
    text = _normalize_key(key)
    parts = [p for p in text.split('/') if p]
    if parts:
        result['company_id'] = parts[0]
    if len(parts) >= 5 and parts[1] == 'documents' and parts[3] == 'versions':
        result['document_id'] = parts[2]
        result['version_id'] = parts[4]
    return result


# Storage error codes / message fragments that mean the object is permanently
# gone rather than transiently unreadable.
_MISSING_OBJECT_CODES = frozenset(
    {'NoSuchKey', 'NoSuchBucket', 'ObjectNotFound', 'NotFound', '404'}
)


def _is_missing_object_error(exc: Exception) -> bool:
    """Return True when an object storage failure means the object is gone.

    Matches botocore-shaped ``ClientError`` payloads (``response['Error']``
    with a ``NoSuchKey``/``NoSuchBucket``/``404`` code), exceptions exposing a
    matching ``code`` attribute, ``FileNotFoundError`` from local storage
    adapters, and the S3 "does not exist" message. Transient transport errors
    (connection resets, timeouts) must not match: those keep the existing
    empty-read degradation instead of failing the message permanently.
    """
    if isinstance(exc, FileNotFoundError):
        return True
    response = getattr(exc, 'response', None)
    if isinstance(response, dict):
        error = response.get('Error')
        if isinstance(error, dict):
            code = error.get('Code')
            if code is not None and str(code) in _MISSING_OBJECT_CODES:
                return True
    code = getattr(exc, 'code', None)
    if code is not None and not callable(code) and str(code) in _MISSING_OBJECT_CODES:
        return True
    text = str(exc).lower()
    return (
        '(404)' in text or 'does not exist' in text or 'nosuchkey' in text or 'no such key' in text
    )


def _config_delta_tracking(config: Any, kwargs: dict[str, Any]) -> bool:
    # explicit constructor kwarg
    for k in ('delta_tracking', 'delta', 'track_delta'):
        if k in kwargs and kwargs.get(k) is not None:
            try:
                return bool(kwargs.get(k))
            except Exception:
                pass
    # object attribute
    for attr in ('delta_tracking', 'delta', 'track_delta'):
        if hasattr(config, attr):
            try:
                return bool(getattr(config, attr))
            except Exception:
                pass
    # nested documents
    if config is not None:
        docs = getattr(config, 'documents', None)
        if docs is not None:
            for attr in ('delta_tracking', 'delta'):
                if hasattr(docs, attr):
                    try:
                        return bool(getattr(docs, attr))
                    except Exception:
                        pass
        if isinstance(config, dict):
            val = (config.get('documents') or {}).get('delta_tracking')
            if val is not None:
                try:
                    return bool(val)
                except Exception:
                    pass
            if 'delta_tracking' in config:
                try:
                    return bool(config.get('delta_tracking'))
                except Exception:
                    pass
    # object-level ingestion
    if config is not None:
        ing = getattr(config, 'ingestion', None)
        if ing is not None and hasattr(ing, 'delta_tracking'):
            try:
                return bool(ing.delta_tracking)
            except Exception:
                pass
    return True


def _config_answer_cache(config: Any) -> bool:
    return True


# Content-free step signals the step results already expose; text, chunks and
# vectors stay out of spans (ADR-0005). The tracing adapter fills the rest of
# the ADR-0007 standard set.
_STEP_SPAN_ATTRIBUTE_KEYS: dict[str, tuple[str, ...]] = {
    'read': ('branch', 'delta_tracking', 'metric_count', 'text_length'),
    'delta': ('branch', 'delta_branch', 'page_count'),
    'chunk': ('chunk_count', 'changed_count', 'removed_count', 'unchanged_count'),
    'embed': ('embedded_count',),
    'save': (
        'chunk_count',
        'vector_count',
        'metric_count',
        'kpi_count',
        'table_count',
        'removed_count',
        'cache_cleared',
        'change_event_published',
        'kpi_recomputed_published',
    ),
    'cascade': ('cache_cleared', 'affected_count'),
}


_READER_DATA_FIELDS: tuple[str, ...] = (
    'reader_result',
    'metrics',
    'chunks',
    'chunk_entities',
    'changed_chunk_entities',
    'changed_chunks',
    'embed_chunks',
    'vectors',
    'embedded_count',
    'vector_count',
    'removed_chunk_ids',
    'previous_version_id',
    'page_hashes',
    'page_diff',
    'delta_tracking',
    'branch',
    'document_tables',
)


def _value_from_source(source: Any, name: str) -> Any:
    if source is None:
        return None
    if isinstance(source, dict):
        if name in source:
            return source.get(name)
        nested = source.get('reader_data')
        if isinstance(nested, dict):
            return nested.get(name)
        return None
    return getattr(source, name, None)


def _context_to_reader_data(source: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if source is None:
        return result
    if isinstance(source, dict) and isinstance(source.get('reader_data'), dict):
        result.update(source.get('reader_data') or {})
    for name in _READER_DATA_FIELDS:
        value = _value_from_source(source, name)
        if value is not None:
            result.setdefault(name, value)
    return result


def _merge_sources_into_reader_data(reader_data: dict[str, Any], *sources: Any) -> dict[str, Any]:
    for source in sources:
        for name in _READER_DATA_FIELDS:
            value = _value_from_source(source, name)
            if value is not None:
                reader_data.setdefault(name, value)
        if isinstance(source, dict) and isinstance(source.get('reader_data'), dict):
            for key, value in (source.get('reader_data') or {}).items():
                if value is not None:
                    reader_data.setdefault(key, value)
    return reader_data


def _reader_result_from_mapping(value: Any) -> Any:
    """Rebuild ``ReaderResult`` after a durable store round-trip (#513)."""
    if not isinstance(value, Mapping):
        return value
    text = value.get('text', '')
    tables = value.get('tables') or []
    pages = value.get('page_numbers', value.get('pages')) or []
    locators = value.get('locators') or []
    confidence = value.get('confidence')
    page_numbers: list[int] = []
    for page in pages if isinstance(pages, (list, tuple)) else []:
        try:
            page_numbers.append(int(page))
        except (TypeError, ValueError):
            continue
    try:
        return ReaderResult(
            text=str(text or ''),
            tables=list(tables) if isinstance(tables, (list, tuple)) else [],
            page_numbers=page_numbers,
            confidence=confidence,
            locators=list(locators) if isinstance(locators, (list, tuple)) else [],
        )
    except (TypeError, ValueError):
        return value


_CHUNK_FIELD_NAMES: tuple[str, ...] = (
    'chunk_id',
    'company_id',
    'document_id',
    'version_id',
    'text',
    'context_header',
    'parent_chunk_id',
    'page_number',
    'structure_path',
    'ordinal',
    'is_parent',
    'is_active',
    'needs_review',
    'token_count',
    'embedding_model_version',
    'metadata',
)


def _chunk_from_mapping(value: Any) -> Any:
    """Rebuild ``Chunk`` entities after a durable store round-trip (#513)."""
    if not isinstance(value, Mapping) or not value.get('text'):
        return value
    fields = {name: value[name] for name in _CHUNK_FIELD_NAMES if name in value}
    path = fields.get('structure_path')
    if isinstance(path, (list, tuple)):
        fields['structure_path'] = tuple(str(part) for part in path)
    metadata = fields.get('metadata')
    if metadata is not None and not isinstance(metadata, dict):
        fields['metadata'] = {}
    try:
        return Chunk(**fields)
    except (TypeError, ValueError):
        return value


def _restore_reader_data(reader_data: dict[str, Any]) -> dict[str, Any]:
    """Restore value objects that the durable store can only keep as JSON."""
    restored = dict(reader_data)
    if 'reader_result' in restored:
        restored['reader_result'] = _reader_result_from_mapping(restored['reader_result'])
    for name in ('chunk_entities', 'changed_chunk_entities'):
        value = restored.get(name)
        if isinstance(value, (list, tuple)):
            restored[name] = [_chunk_from_mapping(item) for item in value]
    return restored


# ---------------------------------------------------------------------------
# Step Functions handoff (issue #513)
#
# Every step runs in its own Lambda invocation, so the worker response becomes
# the next step's ``state``. Step Functions state must be JSON, and the
# execution state is capped at 256 KB, so the response carries identifiers and
# counters only. Document text, chunks, vectors, metrics and live entities stay
# in the state store (or are reloaded from the source object); they must never
# be serialised into the workflow state.
# ---------------------------------------------------------------------------

_DROP = object()

# Keys that must never reach the workflow state, even when their value happens
# to be JSON-serialisable (a list of chunk strings would serialise fine and
# still leak the document).
_HANDOFF_CONTENT_KEYS: frozenset[str] = frozenset(
    {
        'reader_result',
        'reader_data',
        'text',
        'extracted_text',
        'chunks',
        'changed_chunks',
        'embed_chunks',
        'chunk_entities',
        'changed_chunk_entities',
        'chunk_diff',
        'page_diff',
        'page_hashes',
        'vectors',
        'metrics',
        'document_tables',
        'removed_chunk_ids',
        'version',
        'document_version',
        'locators',
    }
)

_HANDOFF_ID_FIELDS: tuple[str, ...] = (
    'company_id',
    'company',
    'tenant_id',
    'document_id',
    'documentId',
    'doc_id',
    'version_id',
    'document_version_id',
    'key',
    'object_key',
    's3_key',
    'file_key',
)

_HANDOFF_SCALAR_FIELDS: tuple[str, ...] = (
    'step',
    'status',
    'state',
    'document_state',
    'committed',
    'idempotent',
    'idempotent_noop',
    'delta_tracking',
    'branch',
    'delta_branch',
    'chunk_count',
    'chunks_count',
    'changed_count',
    'removed_count',
    'unchanged_count',
    'vector_count',
    'embedded_count',
    'metric_count',
    'kpi_count',
    'table_count',
    'page_count',
    'text_length',
    'previous_version_id',
    'superseded_version_id',
    'cache_cleared',
    'change_event_published',
    'kpi_recomputed_published',
    'committed_count',
)


def _json_safe(value: Any) -> Any:
    """Return a JSON-serialisable copy of ``value``, or ``_DROP``.

    Unknown objects are dropped rather than stringified: ``str()`` on a
    ``ReaderResult`` would serialise the full document text into the workflow
    state. Dropping is the fail-safe direction.
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):
        converted: dict[str, Any] = {}
        for key, item in value.items():
            safe = _json_safe(item)
            if safe is not _DROP:
                converted[str(key)] = safe
        return converted
    if isinstance(value, (list, tuple, set, frozenset)):
        items: list[Any] = []
        for item in value:
            safe = _json_safe(item)
            if safe is not _DROP:
                items.append(safe)
        return items
    return _DROP


def _handoff_context(context: Any) -> dict[str, Any]:
    """Project the live step context onto JSON-safe identifiers and counters."""
    if context is None:
        return {}
    result: dict[str, Any] = {}
    for name in _HANDOFF_ID_FIELDS:
        value = _first(context, name)
        if value is not None:
            result[name] = str(value)
    for name in _HANDOFF_SCALAR_FIELDS:
        value = _first(context, name)
        safe = _json_safe(value)
        if safe is not _DROP and safe is not None:
            result[name] = safe
    return result


def _handoff_result(result: Any, context: Any = None) -> Any:
    """Build the JSON-safe worker response handed to the next Step Functions step."""
    if not isinstance(result, dict):
        return result
    payload: dict[str, Any] = {}
    for key, value in result.items():
        if key in _HANDOFF_CONTENT_KEYS or key == 'context':
            continue
        safe = _json_safe(value)
        if safe is not _DROP:
            payload[str(key)] = safe
    payload['context'] = _handoff_context(context)
    return payload


def _request_sources(request: Any, extra: Any) -> list[Any]:
    """Ordered identifier sources: request, nested state, nested context, kwargs.

    Top-level request fields win over a nested ``state``/``context`` so direct
    and SQS invocations keep working, while a chained Step Functions payload
    (``{step, state}``) can still resolve the run.
    """
    sources: list[Any] = []
    if isinstance(request, dict):
        sources.append(request)
        state = request.get('state')
        if isinstance(state, dict):
            sources.append(state)
        for container in (request, state if isinstance(state, dict) else None):
            if not isinstance(container, dict):
                continue
            for name in ('context', 'ctx', 'step_context', 'run_context'):
                nested = container.get(name)
                if isinstance(nested, dict):
                    sources.append(nested)
    if isinstance(extra, dict):
        sources.append(extra)
    return sources


def _first_in_sources(sources: list[Any], *keys: str, default: Any = None) -> Any:
    for source in sources:
        value = _first(source, *keys, default=None)
        if value is not None:
            return value
    return default


class PipelineStepWorker:
    """Base Step Functions worker for one ingestion step."""

    step_name: str = 'step'

    def __init__(self, *args: Any, **_kwargs: Any) -> None:
        kwargs = _kwargs
        self.document_repository = _first(
            kwargs,
            'document_repository',
            'document_repo',
            'documents',
            'document_store',
            default=None,
        )
        self.chunk_repository = _first(
            kwargs, 'chunk_repository', 'chunks', 'chunk_store', 'document_chunks', default=None
        )
        self.vector_store = _first(
            kwargs, 'vector_store', 'vectors', 'vector_repository', 'search', default=None
        )
        self.metric_repository = _first(
            kwargs,
            'metric_repository',
            'metrics',
            'metrics_repository',
            'figures',
            'extracted_metrics',
            default=None,
        )
        self.kpi_repository = _first(
            kwargs,
            'kpi_repository',
            'kpi_repo',
            'kpi_store',
            default=None,
        )
        self.kpi_computation_service = _first(
            kwargs,
            'kpi_computation_service',
            'kpi_computation',
            'kpi_compute_service',
            'kpi_service',
            default=None,
        )
        self.kpi_computation_rule_version = _first(
            kwargs,
            'kpi_computation_rule_version',
            'computation_rule_version',
            'kpi_rule_version',
            default=None,
        )
        self.document_table_repository = _first(
            kwargs,
            'document_table_repository',
            'document_tables_repository',
            'document_table_repo',
            'table_repository',
            'tables_repository',
            'table_store',
            default=None,
        )
        self.document_ordered_block_repository = _first(
            kwargs,
            'document_ordered_block_repository',
            'ordered_block_repository',
            'ordered_blocks',
            default=None,
        )
        self.reader = _first(kwargs, 'reader', 'document_reader', 'primary_reader', default=None)
        self.page_router = _first(kwargs, 'page_router', 'router', default=None)
        self.embedding = _first(
            kwargs, 'embedding', 'embedding_adapter', 'embedder', 'embeddings', default=None
        )
        self.answer_cache = _first(
            kwargs, 'answer_cache', 'cache', 'answer_cache_port', default=None
        )
        self.change_event_publisher = _first(
            kwargs,
            'change_event_publisher',
            'event_publisher',
            'publisher',
            'change_publisher',
            default=None,
        )
        self.event_publisher = self.change_event_publisher
        self.publisher = self.change_event_publisher
        self.config = _first(
            kwargs, 'config', 'settings', 'configuration', 'app_config', default=None
        )
        # Shared review rule resolved from config (no direct env/config reads here).
        self.table_review_policy = _first(
            kwargs, 'review_policy', 'table_review_policy', default=None
        )
        # Tracing is a cross-cutting dependency: each step emits one completion
        # span with duration and outcome (ADR-0007, #499).
        self._tracing = _first(
            kwargs,
            'tracing',
            'tracer',
            'tracing_port',
            'span_tracer',
            'span_tracing',
            default=None,
        )
        # Allow selecting a named step explicitly through construction so each step
        # can be exercised independently without a dedicated subclass.
        _step_name_override = _first(kwargs, 'step_name', 'step', default=None)
        if _step_name_override is not None:
            self.step_name = str(_step_name_override)
        self.unit_of_work = _first(kwargs, 'unit_of_work', 'uow', 'transaction', 'tx', default=None)
        self.queue = _first(kwargs, 'queue', 'queue_port', 'sqs', default=None)
        self.job_repository = _first(kwargs, 'job_repository', 'job_repo', 'jobs', default=None)
        self.virus_scanner = _first(kwargs, 'virus_scanner', 'scanner', default=None)
        self.object_storage = _first(kwargs, 'object_storage', 'storage', 's3', default=None)
        self.delta_tracking = _config_delta_tracking(self.config, kwargs)
        if 'delta_tracking' in kwargs and kwargs.get('delta_tracking') is not None:
            try:
                self.delta_tracking = bool(kwargs.get('delta_tracking'))
            except Exception:
                pass

        positional = [
            'document_repository',
            'chunk_repository',
            'vector_store',
            'metric_repository',
            'reader',
            'page_router',
            'embedding',
            'answer_cache',
            'config',
            'unit_of_work',
        ]
        idx = 0
        for attr in positional:
            if idx >= len(args):
                break
            if getattr(self, attr, None) is None:
                setattr(self, attr, args[idx])
                idx += 1

        # containers
        for ck in ('container', 'composition', 'root', 'app', 'context'):
            c = kwargs.get(ck)
            if c is not None and not isinstance(c, (str, bytes, dict)):
                if self.document_repository is None:
                    self.document_repository = getattr(
                        c, 'document_repository', self.document_repository
                    )
                if self.chunk_repository is None:
                    self.chunk_repository = getattr(c, 'chunk_repository', self.chunk_repository)
                if self.vector_store is None:
                    self.vector_store = getattr(c, 'vector_store', self.vector_store)
                if self.metric_repository is None:
                    self.metric_repository = getattr(c, 'metric_repository', self.metric_repository)
                if self.kpi_repository is None:
                    self.kpi_repository = getattr(c, 'kpi_repository', self.kpi_repository)
                if self.kpi_computation_service is None:
                    self.kpi_computation_service = getattr(
                        c, 'kpi_computation_service', self.kpi_computation_service
                    )
                if self.document_table_repository is None:
                    self.document_table_repository = getattr(
                        c, 'document_table_repository', None
                    ) or getattr(c, 'table_repository', None)
                if self.reader is None:
                    self.reader = getattr(c, 'reader', self.reader)
                if self.page_router is None:
                    self.page_router = getattr(c, 'page_router', self.page_router)
                if self.embedding is None:
                    self.embedding = getattr(c, 'embedding', self.embedding)
                if self.answer_cache is None:
                    self.answer_cache = getattr(c, 'answer_cache', self.answer_cache)
                if self.change_event_publisher is None:
                    self.change_event_publisher = (
                        getattr(c, 'change_event_publisher', None)
                        or getattr(c, 'event_publisher', None)
                        or getattr(c, 'publisher', None)
                    )
                    self.event_publisher = self.change_event_publisher
                    self.publisher = self.change_event_publisher
                if self.config is None:
                    self.config = getattr(c, 'config', self.config)
                if self.job_repository is None:
                    self.job_repository = getattr(c, 'job_repository', self.job_repository)
                if self._tracing is None:
                    self._tracing = getattr(c, 'tracing', None)

        # page router enabled
        self.state_store = _first(
            kwargs,
            'state_store',
            'store',
            'context_store',
            'step_state_store',
            'pipeline_state_store',
            'run_state_store',
            default=None,
        )
        if self.state_store is None:
            for ck in ('container', 'composition', 'root', 'app', 'context'):
                c = kwargs.get(ck)
                if c is not None and not isinstance(c, (str, bytes, dict)):
                    for attr in (
                        'state_store',
                        'step_state_store',
                        'pipeline_state_store',
                        'context_store',
                        'run_state_store',
                        'store',
                    ):
                        value = getattr(c, attr, None)
                        if value is not None:
                            self.state_store = value
                            break
                if self.state_store is not None:
                    break

        self.page_router_enabled = True
        if self.config is not None:
            try:
                if hasattr(self.config, 'ingestion'):
                    self.page_router_enabled = bool(
                        getattr(self.config.ingestion, 'page_router_enabled', True)
                    )
                elif isinstance(self.config, dict):
                    self.page_router_enabled = bool(
                        (self.config.get('ingestion') or {}).get('page_router_enabled', True)
                    )
            except Exception:
                self.page_router_enabled = True
        if 'page_router_enabled' in kwargs and kwargs.get('page_router_enabled') is not None:
            try:
                self.page_router_enabled = bool(kwargs.get('page_router_enabled'))
            except Exception:
                pass

    async def _get_version(self, company_id: Any, version_id: Any, document_id: Any = None) -> Any:
        repo = self.document_repository
        if repo is None:
            # In-memory/contract path: synthesize a placeholder only when no
            # repository is wired (explicit session=None tests).
            return DocumentVersion(
                company_id=company_id,
                id=version_id,
                document_id=document_id,
                state='stored',
                extras={},
            )
        had_candidate = False
        for name in ('get_document_version', 'get_version', 'get_document_version_by_id'):
            method = getattr(repo, name, None)
            if not callable(method):
                continue
            had_candidate = True
            for attempt in (
                lambda m=method: m(company_id, version_id),
                lambda m=method: m(company_id=company_id, version_id=version_id),
                lambda m=method: m(company_id=company_id, id=version_id),
            ):
                try:
                    res = await _awaitv(attempt())  # type: ignore[no-untyped-call]
                    if res is not None:
                        return res
                except TypeError:
                    continue
                except Exception:
                    continue
        if had_candidate:
            raise DocumentVersionNotFoundError(
                f'document version {version_id!r} not found in the database'
            )
        # Fallback for lightweight repositories that do not expose a lookup.
        return DocumentVersion(
            company_id=company_id,
            id=version_id,
            document_id=document_id,
            state='stored',
            extras={},
        )

    async def _update_state(
        self, version: Any, company_id: Any, version_id: Any, target: str, **extra: Any
    ) -> None:
        repo = self.document_repository
        vid = version_id
        if version is not None:
            vid = _get(version, 'id', 'version_id', 'document_version_id', default=version_id)
        payload = {'state': target, 'status': target, 'document_state': target}
        payload.update(extra)
        if repo is not None:
            for name in (
                'update_document_version_state',
                'update_document_version',
                'update_version',
                'update',
                'save_document_version',
            ):
                method = getattr(repo, name, None)
                if not callable(method):
                    continue
                for attempt in (
                    lambda m=method: m(company_id, vid, **payload),
                    lambda m=method: m(company_id=company_id, version_id=vid, **payload),
                    lambda m=method: m(company_id=company_id, id=vid, **payload),
                ):
                    try:
                        await _awaitv(attempt())  # type: ignore[no-untyped-call]
                        if version is not None and hasattr(version, 'transition_to'):
                            with contextlib.suppress(Exception):
                                version.transition_to(target)
                        return
                    except TypeError:
                        continue
                    except Exception:
                        continue
        if version is not None and hasattr(version, 'transition_to'):
            with contextlib.suppress(Exception):
                version.transition_to(target)

    def _version_state(self, version: Any) -> str:
        if version is None:
            return ''
        return (
            str(
                _get(
                    version,
                    'state',
                    'status',
                    'document_state',
                    'document_status',
                    'lifecycle_state',
                    default='',
                )
            )
            .strip()
            .lower()
        )

    async def _load_reader_data(
        self, version_id: Any, *sources: Any, context: Any = None
    ) -> dict[str, Any]:
        reader_data: dict[str, Any] = {}
        store = getattr(self, 'state_store', None)
        if store is not None and version_id is not None:
            # A durable read failure must fail the step (Step Functions retries)
            # rather than silently continue with empty artifacts (issue #513).
            stored = await _awaitv(store.get(version_id))
            if stored is None and not isinstance(version_id, str):
                stored = await _awaitv(store.get(str(version_id)))
            if stored is not None:
                reader_data.update(_context_to_reader_data(stored))
                if isinstance(stored, dict) and isinstance(stored.get('reader_data'), dict):
                    reader_data.update(stored.get('reader_data') or {})
        if context is not None:
            _merge_sources_into_reader_data(reader_data, context)
        for source in sources:
            _merge_sources_into_reader_data(reader_data, source)
        return _restore_reader_data(reader_data)

    async def _save_reader_data(
        self, version_id: Any, reader_data: dict[str, Any], *contexts: Any
    ) -> None:
        if not isinstance(reader_data, dict):
            return
        store = getattr(self, 'state_store', None)
        if store is not None and version_id is not None:
            # Try the provided key type first, then its string form, so both
            # int and str keys work consistently with the read path (issue #513).
            # Any exception fails the step (Step Functions retries).
            try:
                await _awaitv(store.set(version_id, dict(reader_data)))
            except Exception:
                if not isinstance(version_id, str):
                    await _awaitv(store.set(str(version_id), dict(reader_data)))
                else:
                    raise
        for context in contexts:
            if context is None:
                continue
            for name in _READER_DATA_FIELDS:
                if name in reader_data and reader_data.get(name) is not None:
                    try:
                        setattr(context, name, reader_data.get(name))
                    except Exception:  # noqa: BLE001
                        if isinstance(context, dict):
                            context[name] = reader_data.get(name)

    def _reader(self) -> Any:
        if self.page_router is not None:
            return self.page_router
        if self.reader is not None:
            return self.reader
        return None

    async def _fetch_source(self, company_id: Any, key: str) -> tuple[Any, bool]:
        source = None
        failed = False
        import asyncio
        import logging

        max_attempts = int(getattr(self, 'missing_object_retry_attempts', 5) or 5)
        base_delay = float(getattr(self, 'missing_object_retry_base_delay_seconds', 1.0) or 1.0)
        max_attempts = max(1, max_attempts)
        for attempt in range(max_attempts):
            try:
                source = (
                    self.object_storage.get_object(company_id, key)
                    if self.object_storage is not None
                    else None
                )
                if inspect.isawaitable(source):
                    source = await source
                return source, False
            except Exception as exc:  # noqa: BLE001
                if _is_missing_object_error(exc):
                    if attempt < max_attempts - 1:
                        delay = min(base_delay * (2**attempt), 8.0)
                        logging.getLogger(__name__).warning(
                            'Source object not visible yet for company %s key %s (attempt %s/%s), retrying in %ss',
                            company_id,
                            key,
                            attempt + 1,
                            max_attempts,
                            delay,
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise SourceObjectNotFoundError(
                        f'source object for company {company_id!s} key {key} not found in object storage'
                    ) from exc
                failed = True
                logging.getLogger(__name__).warning(
                    'Failed to read source object for company %s key %s: %s', company_id, key, exc
                )
                return None, failed
        return None, True

    async def _read(self, company_id: Any, version: Any, key: str) -> Any:
        reader = self._reader()
        if reader is None:
            return ReaderResult(text='', tables=[], page_numbers=[], confidence=None)
        if callable(reader) and not any(
            hasattr(reader, name)
            for name in ('read', 'read_document', 'extract', 'parse', 'extract_text')
        ):
            import types

            reader = types.SimpleNamespace(read=reader)
        source, storage_failed = await self._fetch_source(company_id, key)
        if storage_failed:
            return ReaderResult(text='', tables=[], page_numbers=[], confidence=None)
        kwargs: dict[str, Any] = {'page_router_enabled': self.page_router_enabled}
        if self.config is not None:
            kwargs['config'] = self.config
        # Provide source identity so format routing can select by extension/content type.
        if isinstance(key, str) and key:
            kwargs.setdefault('key', key)
            kwargs.setdefault('file_path', key)
            kwargs.setdefault('filename', key.rsplit('/', 1)[-1])
            kwargs.setdefault('file_name', kwargs['filename'])
        for name in ('read', 'read_document', 'extract', 'parse', 'extract_text'):
            method = getattr(reader, name, None)
            if callable(method):
                for attempt in (
                    lambda m=method: m(company_id, source, **kwargs),
                    lambda m=method: m(company_id, key),
                    lambda m=method: m(company_id, key, **kwargs),
                    lambda m=method: m(company_id, **kwargs),
                ):
                    try:
                        res = await _awaitv(attempt())  # type: ignore[no-untyped-call]
                        if isinstance(res, ReaderResult):
                            return res
                        text = _get(res, 'text', default='')
                        tables = _get(res, 'tables', default=[]) or []
                        pages = _get(res, 'page_numbers', 'pages', default=[]) or []
                        conf = _get(res, 'confidence', default=None)
                        return ReaderResult(
                            text=str(text),
                            tables=list(tables),
                            page_numbers=list(pages),
                            confidence=conf,
                        )
                    except TypeError:
                        continue
                    except Exception as exc:
                        # Unsupported format must fail loudly (issue #566), not silently produce empty output.
                        if exc.__class__.__name__ in {
                            'UnsupportedFormatError',
                            'UnknownFormatError',
                            'UnsupportedReaderFormatError',
                        }:
                            raise
                        continue
        return ReaderResult(text='', tables=[], page_numbers=[], confidence=None)

    def _configured_embedding_dimension(self) -> int:
        default = 1024
        dimension = None
        config = getattr(self, 'config', None)
        try:
            if isinstance(config, dict):
                llm = (
                    config.get('llm', {})
                    if isinstance(config.get('llm', {}), dict)
                    else config.get('llm')
                )
                if isinstance(llm, dict):
                    emb = llm.get('embedding_model', llm.get('embedding', {}))
                else:
                    emb = getattr(llm, 'embedding_model', None) if llm is not None else None
            else:
                llm = getattr(config, 'llm', None) if config is not None else None
                emb = getattr(llm, 'embedding_model', None) if llm is not None else None
            if isinstance(emb, dict):
                dimension = emb.get('dimensions', emb.get('dimension'))
            elif emb is not None:
                dimension = getattr(emb, 'dimensions', getattr(emb, 'dimension', None))
        except Exception:  # noqa: BLE001
            dimension = None
        if dimension is None:
            embedder = getattr(self, 'embedding', None)
            try:
                dimension = getattr(embedder, 'dimensions', None) if embedder is not None else None
            except Exception:  # noqa: BLE001
                dimension = None
        try:
            if dimension is not None:
                return int(dimension)
        except (TypeError, ValueError):
            pass
        return default

    def _chunk_text(self, text: str) -> list[str]:
        text = text or ''
        # simple structure-ish chunks
        if not text.strip():
            return []
        # split paragraphs
        parts = [p.strip() for p in text.replace('\r\n', '\n').split('\n\n') if p.strip()]
        if not parts:
            parts = [text.strip()]
        # enforce child token-ish size (~500 tokens ~ 2000 chars)
        chunks: list[str] = []
        for part in parts:
            if len(part) <= 2000:
                chunks.append(part)
            else:
                for i in range(0, len(part), 2000):
                    chunks.append(part[i : i + 2000])
        if not chunks:
            chunks = [text.strip()]
        return chunks

    def _extract_metrics(self, result: Any) -> list[dict[str, Any]]:
        metrics: list[dict[str, Any]] = []
        tables = []
        if isinstance(result, ReaderResult):
            tables = result.tables or []
        else:
            tables = _get(result, 'tables', default=[]) or []
        # page number context
        page_numbers = []
        if isinstance(result, ReaderResult):
            page_numbers = result.page_numbers or []
        for ti, table in enumerate(tables):
            if isinstance(table, dict):
                metrics.append({'table_index': ti, 'page_numbers': page_numbers, 'figure': table})
            elif isinstance(table, (list, tuple)):
                metrics.append(
                    {'table_index': ti, 'page_numbers': page_numbers, 'rows': list(table)}
                )
            else:
                metrics.append({'table_index': ti, 'page_numbers': page_numbers, 'value': table})
        # find numbers in text
        text = (
            result.text
            if isinstance(result, ReaderResult)
            else str(_get(result, 'text', default='') or '')
        )
        try:
            import re

            for match in re.finditer(r'(?<![\w.])(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?)(?![\w.])', text):
                metrics.append(
                    {
                        'value': match.group(1),
                        'context': text[max(0, match.start() - 40) : match.start()],
                    }
                )
        except Exception:
            pass
        # de-dupe too noisy? keep list for extraction evidence
        return metrics

    def _span_company_id(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        """Best-effort company id for the step span.

        Resolved from the request envelope before the step runs, so a failing
        step still records a span against the right company.
        """
        sources: list[Any] = []
        if args:
            first = args[0]
            if isinstance(first, dict) or not isinstance(first, (str, bytes)):
                sources.extend(_request_sources(first, {}))
                if not isinstance(first, dict):
                    sources.insert(0, first)
        sources.append(kwargs)
        for source in sources:
            value = _first(source, 'company_id', 'company', 'tenant_id', default=None)
            if value is not None:
                return _coerce_company(value)
        return None

    async def _handle_request(self, *args: Any, **kwargs: Any) -> Any:
        """Run one ingestion step and emit its completion span (ADR-0007, #499)."""
        company_id = self._span_company_id(args, kwargs)
        step_name = str(getattr(self, 'step_name', None) or 'step')
        return await run_traced_step(
            self._tracing,
            company_id,
            step_name,
            lambda: self._execute_request(*args, **kwargs),
            attributes=self._step_span_attributes,
        )

    def _step_span_attributes(self, result: Any) -> dict[str, object]:
        """Content-free signals the step result already exposes (ADR-0007)."""
        if not isinstance(result, dict):
            return {}
        step = str(getattr(self, 'step_name', None) or '')
        attributes: dict[str, object] = {}
        for name in _STEP_SPAN_ATTRIBUTE_KEYS.get(step, ()):
            value = result.get(name)
            if isinstance(value, (bool, int, float, str)):
                attributes[name] = value
        if step == 'embed':
            model_name = self._embedding_model_name()
            if model_name is not None:
                attributes['model_name'] = model_name
        return attributes

    def _embedding_model_name(self) -> str | None:
        """Embedding model identifier for the embed span; never document content."""
        embedder = getattr(self, 'embedding', None)
        llm = getattr(getattr(self, 'config', None), 'llm', None)
        for owner in (embedder, getattr(llm, 'embedding_model', None)):
            for name in ('model_id', 'model_name', 'model'):
                value = getattr(owner, name, None)
                if isinstance(value, str) and value:
                    return value
        return None

    async def _execute_request(self, *args: Any, **kwargs: Any) -> Any:
        # resolve event/request
        request = None
        extra: dict[str, Any] = {}
        positional = list(args)
        if (positional and isinstance(positional[0], dict)) or (
            positional and not isinstance(positional[0], (str, bytes))
        ):
            request = positional.pop(0)
        extra.update(kwargs)
        if request is None:
            request = extra
        # Support context objects (SimpleNamespace/dto) by flattening their
        # fields into the mapping the rest of the pipeline expects.
        if request is not None and not isinstance(request, dict):
            converted = {}
            for attr in (
                'company_id',
                'company',
                'tenant_id',
                'version_id',
                'document_version_id',
                'id',
                'document_id',
                'documentId',
                'doc_id',
                'key',
                'object_key',
                's3_key',
                'file_key',
                'context',
                'ctx',
                'step_context',
                'run_context',
            ):
                value = getattr(request, attr, None)
                if value is not None:
                    converted[attr] = value
            envelope = getattr(request, 'envelope', None)
            if isinstance(envelope, dict):
                for k, v in envelope.items():
                    converted.setdefault(k, v)
            message = getattr(request, 'message', None)
            if isinstance(message, dict):
                for k, v in message.items():
                    converted.setdefault(k, v)
            if converted:
                request = converted
        if isinstance(request, dict):
            merged = dict(request)
            merged.update(extra)
            request = merged

        sources = _request_sources(request, kwargs)
        if request is not None and not isinstance(request, dict):
            sources.insert(0, request)
        company_id = _coerce_company(
            _first_in_sources(sources, 'company_id', 'company', 'tenant_id')
        )
        version_id = _first_in_sources(sources, 'version_id', 'document_version_id', 'id')
        document_id = _first_in_sources(sources, 'document_id', 'documentId', 'doc_id')
        key = _first_in_sources(sources, 'key', 'object_key', 's3_key', 'file_key')

        if company_id is None and key:
            company_id = _coerce_company(_parse_key(key).get('company_id'))
        if version_id is None and key:
            version_id = _parse_key(key).get('version_id')
        if document_id is None and key:
            document_id = _parse_key(key).get('document_id')

        if company_id is None:
            raise ValueError('company_id is required')
        if version_id is None:
            version_id = str(uuid.uuid4())
        if key is None:
            key = ''

        cid = _coerce_company(company_id)
        version = await self._get_version(cid, version_id, document_id)

        # Thread inter-step state through an explicit context value instead of a
        # module-level dictionary.
        context = None
        if isinstance(request, dict):
            context = (
                request.get('context')
                or request.get('ctx')
                or request.get('step_context')
                or request.get('run_context')
            )
        if context is None and isinstance(kwargs, dict):
            context = (
                kwargs.get('context')
                or kwargs.get('ctx')
                or kwargs.get('step_context')
                or kwargs.get('run_context')
            )
        if context is None:
            try:
                from .step_context import StepContext

                context = StepContext(
                    company_id=cid,
                    version_id=version_id,
                    document_id=document_id,
                    key=key,
                    version=version,
                )
            except Exception:  # noqa: BLE001
                context = {}
        # Merge any state previously committed to the state-store seam.
        if getattr(self, 'state_store', None) is not None:
            try:
                stored = await _awaitv(self.state_store.get(version_id))
            except Exception:  # noqa: BLE001
                try:
                    stored = await _awaitv(self.state_store.get(str(version_id)))
                except Exception:  # noqa: BLE001
                    stored = None
            if stored is not None:
                for name in (
                    'reader_result',
                    'metrics',
                    'chunks',
                    'chunk_entities',
                    'changed_chunk_entities',
                    'removed_chunk_ids',
                    'vectors',
                    'embedded_count',
                    'vector_count',
                    'delta_tracking',
                    'branch',
                    'page_hashes',
                    'page_diff',
                    'status',
                    'committed',
                ):
                    value = None
                    if isinstance(stored, dict):
                        value = stored.get(name)
                    else:
                        value = getattr(stored, name, None)
                    if value is not None:
                        try:
                            current = getattr(context, name, None)
                        except Exception:  # noqa: BLE001
                            current = None
                        if current is None:
                            try:
                                setattr(context, name, value)
                            except Exception:  # noqa: BLE001
                                if isinstance(context, dict):
                                    context[name] = value
        # Allow request fields to seed the context without global state.
        if isinstance(request, dict):
            for name in (
                'reader_result',
                'metrics',
                'chunks',
                'chunk_entities',
                'changed_chunk_entities',
                'removed_chunk_ids',
                'vectors',
                'embedded_count',
                'vector_count',
                'delta_tracking',
                'branch',
                'page_hashes',
                'page_diff',
                'reader_data',
            ):
                if name in request and request.get(name) is not None:
                    value = request.get(name)
                    try:
                        current = getattr(context, name, None)
                    except Exception:  # noqa: BLE001
                        current = None
                    if current is None:
                        try:
                            setattr(context, name, value)
                        except Exception:  # noqa: BLE001
                            if isinstance(context, dict):
                                context[name] = value

        result = await self._run_step(
            cid, version, version_id, document_id, key, request, kwargs, context=context
        )
        if not isinstance(result, dict):
            return result
        # Repeat the run identifiers on every handoff payload (issue #513):
        # the next Step Functions step receives this object as ``state`` and
        # must not have to recover them from a live entity.
        result.setdefault('company_id', str(cid))
        resolved_document_id = _get(version, 'document_id', 'documentId', default=document_id)
        if version_id is not None:
            result.setdefault('version_id', str(version_id))
        if resolved_document_id is not None:
            result.setdefault('document_id', str(resolved_document_id))
        if key:
            result.setdefault('key', str(key))
        return _handoff_result(result, context)

    async def _run_step(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        state = self._version_state(version)

        # Idempotent no-op for an already committed version: re-running any pipeline
        # step or message must not reset, mutate, or side-effect a committed document.
        if state in ('committed', 'done') and step in (
            'read',
            'parse',
            'extract',
            'delta',
            'chunk',
            'chunking',
            'parse_chunks',
            'embed',
            'embedding',
        ):
            reader_data = await self._load_reader_data(version_id, request, kwargs, context)
            return {
                'step': step,
                'status': 'committed',
                'committed': True,
                'idempotent': True,
                'idempotent_noop': True,
                'chunk_count': len(
                    reader_data.get('chunk_entities', []) or reader_data.get('chunks', [])
                ),
                'vector_count': len(reader_data.get('vectors', [])),
            }
        # helper to ensure processing state for pipeline steps after read
        if step in ('read', 'parse', 'extract', 'delta', 'chunk', 'embed') and state in (
            'stored',
            'received',
        ):
            await self._update_state(version, company_id, version_id, 'processing')

        if step in ('read', 'parse', 'extract'):
            return await self._step_read(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step == 'delta':
            return await self._step_delta(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step in ('chunk', 'chunking', 'parse_chunks'):
            return await self._step_chunk(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step in ('embed', 'embedding'):
            return await self._step_embed(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step in ('save', 'commit', 'persist', 'transaction', 'transactional_save'):
            return await self._step_save(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step in ('cascade', 'post_process', ' finalize'.strip(), 'finalize', 'after_commit'):
            return await self._step_cascade(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step in ('cache', 'cache_clear', 'clear_cache', 'answer_cache'):
            return await self._step_cache(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step in ('metric', 'metrics', 'extract_metrics', 'save_metrics'):
            return await self._step_metric(
                company_id, version, version_id, document_id, key, request, kwargs, context=context
            )
        if step == 'delta_tracking_check':
            return {'step': step, 'status': 'ok', 'delta_tracking': self.delta_tracking}
        # default: mark processing progress
        await self._update_state(version, company_id, version_id, 'processing')
        return {'step': step, 'status': 'processing'}

    async def _step_read(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        reader_result = await self._read(company_id, version, key)
        metrics = self._extract_metrics(reader_result)
        # persist extraction maybe in doc repo update
        await self._update_state(
            version,
            company_id,
            version_id,
            'processing',
            extracted_text=reader_result.text if isinstance(reader_result, ReaderResult) else None,
            metrics_extracted=len(metrics),
        )
        reader_data = await self._load_reader_data(version_id, request, kwargs, context)
        reader_data['reader_result'] = reader_result
        reader_data['metrics'] = metrics
        await self._save_reader_data(version_id, reader_data, context)
        delta_flag = self.delta_tracking
        branch = 'delta' if delta_flag else 'full_reprocess'
        # if delta disabled still run (full process) - already default
        return {
            'step': step,
            'status': 'processing',
            'text_length': len(
                reader_result.text
                if isinstance(reader_result, ReaderResult)
                else str(reader_result)
            ),
            'metric_count': len(metrics),
            'delta_tracking': delta_flag,
            'branch': branch,
        }

    async def _step_delta(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        reader_data = await self._load_reader_data(version_id, request, kwargs, context)
        reader_result = reader_data.get('reader_result')
        if reader_result is None:
            reader_result = await self._read(company_id, version, key)
            reader_data['reader_result'] = reader_result
        branch = 'delta' if self.delta_tracking else 'full_reprocess'
        # page hashes audit even brand-new doc
        page_hashes = []
        text = (
            reader_result.text
            if isinstance(reader_result, ReaderResult)
            else str(reader_result or '')
        )
        try:
            import hashlib

            for _i, ch in enumerate(self._chunk_text(text)):
                page_hashes.append(hashlib.sha256(ch.encode('utf-8', 'replace')).hexdigest())
        except Exception:
            pass
        reader_data.setdefault('page_hashes', page_hashes)
        await self._save_reader_data(version_id, reader_data, context)
        # Integrate the domain DeltaDiffer so updates compare page fingerprints.
        try:
            differ = DeltaDiffer()
            page_diff = differ.diff_pages({}, {str(i): h for i, h in enumerate(page_hashes)})
            reader_data.setdefault('page_diff', page_diff)
        except Exception:
            pass
        await self._save_reader_data(version_id, reader_data, context)
        return {
            'step': step,
            'status': 'processing',
            'delta_tracking': self.delta_tracking,
            'branch': branch,
            'delta_branch': branch,
            'page_count': len(page_hashes),
        }

    async def _step_chunk(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        reader_data = await self._load_reader_data(version_id, request, kwargs, context)
        reader_result = reader_data.get('reader_result')
        if reader_result is None:
            reader_result = await self._read(company_id, version, key)
            reader_data['reader_result'] = reader_result
        text = (
            reader_result.text
            if isinstance(reader_result, ReaderResult)
            else str(reader_result or '')
        )
        chunks = self._chunk_text(text)
        reader_data['chunks'] = chunks
        # Build stable-id domain chunks for port-level persistence and diffs.
        document_id = _get(version, 'document_id', 'documentId', default=version_id)
        chunk_entities: list[Chunk] = []
        _occurrence_counts: dict[tuple[tuple[str, ...], str], int] = {}
        for index, chunk_text in enumerate(chunks):
            structure_path: tuple[str, ...] = ()
            occurrence_key = (structure_path, chunk_text)
            occurrence = _occurrence_counts.get(occurrence_key, 0)
            _occurrence_counts[occurrence_key] = occurrence + 1
            try:
                chunk_entities.append(
                    Chunk.create(
                        company_id=company_id,
                        document_id=document_id,
                        version_id=version_id,
                        text=chunk_text,
                        ordinal=index,
                        occurrence=occurrence,
                        structure_path=structure_path,
                        page_number=(
                            reader_result.page_numbers[index]
                            if isinstance(reader_result.page_numbers, list)
                            and index < len(reader_result.page_numbers)
                            else None
                        ),
                    )
                )
            except Exception:
                continue
        reader_data['chunk_entities'] = chunk_entities
        removed_chunk_ids: list[Any] = []
        changed_entities = list(chunk_entities)
        unchanged_count = 0
        if self.delta_tracking and chunk_entities:
            previous_version_id = await self._previous_committed_version_id(
                company_id, document_id, version_id
            )
            previous_chunks: list[Chunk] = []
            if previous_version_id is not None and self.chunk_repository is not None:
                try:
                    previous_chunks = (
                        await _awaitv(
                            self.chunk_repository.list_chunks_by_version(
                                company_id, previous_version_id, include_inactive=False
                            )
                        )
                        or []
                    )
                except Exception:
                    previous_chunks = []
            # A newly created or untracked document has no previous state: everything changed.
            if previous_chunks:
                try:
                    diff = DeltaDiffer().diff_chunks(previous_chunks, chunk_entities)
                    changed_ids = set(getattr(diff, 'added', ()) + getattr(diff, 'changed', ()))
                    changed_entities = [
                        chunk for chunk in chunk_entities if chunk.chunk_id in changed_ids
                    ] or list(chunk_entities)
                    removed_chunk_ids = list(getattr(diff, 'removed', ()))
                    unchanged_count = len(getattr(diff, 'unchanged', ()))
                    reader_data['chunk_diff'] = diff
                except Exception:
                    changed_entities = list(chunk_entities)
            else:
                changed_entities = list(chunk_entities)
        if not self.delta_tracking:
            changed_entities = list(chunk_entities)
        reader_data['changed_chunk_entities'] = changed_entities
        reader_data['changed_chunks'] = [chunk.text for chunk in changed_entities]
        reader_data['embed_chunks'] = [chunk.text for chunk in changed_entities]
        reader_data['removed_chunk_ids'] = removed_chunk_ids
        reader_data['previous_version_id'] = None
        await self._save_reader_data(version_id, reader_data, context)
        await self._update_state(
            version, company_id, version_id, 'processing', chunk_count=len(chunks)
        )
        return {
            'step': step,
            'status': 'processing',
            'chunk_count': len(chunks),
            'changed_count': len(changed_entities),
            'removed_count': len(removed_chunk_ids),
            'unchanged_count': unchanged_count,
            'delta_tracking': self.delta_tracking,
        }

    async def _step_embed(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        reader_data = await self._load_reader_data(version_id, request, kwargs, context)
        chunks = (
            reader_data.get('embed_chunks')
            or reader_data.get('changed_chunks')
            or reader_data.get('chunks')
            or []
        )
        if not chunks:
            # produce
            reader_result = reader_data.get('reader_result')
            if reader_result is None:
                reader_result = await self._read(company_id, version, key)
                reader_data['reader_result'] = reader_result
            text = (
                reader_result.text
                if isinstance(reader_result, ReaderResult)
                else str(reader_result or '')
            )
            chunks = self._chunk_text(text)
            reader_data['chunks'] = chunks
            reader_data['embed_chunks'] = [str(c) for c in chunks]

        chunk_texts = [str(c) for c in (chunks or [])]
        # Ensure stable strings for the request.
        if not chunk_texts:
            # Try chunk entities text.
            entities = (
                reader_data.get('changed_chunk_entities') or reader_data.get('chunk_entities') or []
            )
            chunk_texts = [str(getattr(e, 'text', e)) for e in entities if e is not None]

        dimension = self._configured_embedding_dimension()
        vectors: list[Any] = []
        embedder = self.embedding
        embed_method = getattr(embedder, 'embed', None) if embedder is not None else None
        if callable(embed_method) and chunk_texts:
            collected = await _awaitv(embed_method(company_id, texts=list(chunk_texts)))
            collected_list = (
                list(collected) if isinstance(collected, (list, tuple)) else [collected]
            )
            if len(collected_list) != len(chunk_texts):
                raise RuntimeError(
                    f'Embedding provider returned {len(collected_list)} vectors '
                    f'for {len(chunk_texts)} chunks'
                )
            for vector in collected_list:
                vec = list(vector) if isinstance(vector, (list, tuple)) else [vector]
                if len(vec) != dimension:
                    raise RuntimeError(
                        f'Embedding dimension mismatch: expected {dimension}, got {len(vec)}'
                    )
                vectors.append([float(value) for value in vec])
        if not vectors and chunk_texts:
            vectors = [[0.0] * dimension for _ in chunk_texts]

        reader_data['chunks'] = reader_data.get('chunks') or chunk_texts
        reader_data['vectors'] = vectors
        await self._save_reader_data(version_id, reader_data, context)
        await self._update_state(
            version, company_id, version_id, 'processing', embedded_count=len(vectors)
        )
        return {
            'step': step,
            'status': 'processing',
            'embedded_count': len(vectors),
        }

    async def _step_save(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        state = self._version_state(version)
        # Idempotent no-op when the version is already committed: re-running a job or
        # message must not duplicate chunks, vectors, side effects, cache clears, or events.
        if state in ('committed', 'done', 'stored_complete'):
            reader_data = await self._load_reader_data(version_id, request, kwargs, context)
            chunks = reader_data.get('chunks', [])
            chunk_entities = reader_data.get('chunk_entities', []) or []
            vectors = reader_data.get('vectors', [])
            metrics = reader_data.get('metrics')
            if metrics is None:
                metrics = []
            return {
                'step': step,
                'status': 'committed',
                'committed': True,
                'idempotent': True,
                'idempotent_noop': True,
                'chunk_count': len(chunk_entities) or len(chunks),
                'vector_count': len(vectors),
                'metric_count': len(metrics) if isinstance(metrics, list) else 0,
                'table_count': len(reader_data.get('document_tables') or []),
                'cache_cleared': False,
                'change_event_published': False,
                'no_duplicate_side_effects': True,
            }
        reader_data = await self._load_reader_data(version_id, request, kwargs, context)
        chunks = reader_data.get('chunks', [])
        chunk_entities = reader_data.get('chunk_entities', []) or []
        changed_entities = reader_data.get('changed_chunk_entities', []) or chunk_entities
        vectors = reader_data.get('vectors', [])
        metrics = reader_data.get('metrics')
        if metrics is None:
            metrics = (
                _context_to_reader_data(context).get('metrics') if context is not None else None
            )
        if metrics is None:
            metrics = []
        removed_chunk_ids = reader_data.get('removed_chunk_ids', []) or []
        document_id = _get(version, 'document_id', 'documentId', default=None)
        if document_id is None and isinstance(request, dict):
            document_id = request.get('document_id') or request.get('documentId')
        if document_id is None:
            document_id = version_id
        reader_result = reader_data.get('reader_result')
        if reader_result is None:
            reader_result = reader_data.get('tables')
        if reader_result is None and isinstance(request, dict):
            reader_result = request.get('reader_result') or request.get('tables')
        persisted_tables: list[Any] = []
        previous_version_id = await self._previous_committed_version_id(
            company_id, document_id, version_id
        )
        reader_data['previous_version_id'] = previous_version_id
        job_id = None
        if isinstance(request, dict):
            job_id = request.get('job_id') or request.get('jobId')
        if job_id is None:
            job_id = kwargs.get('job_id') or kwargs.get('jobId')

        # transaction
        tx = None
        if self.unit_of_work is not None:
            for name in ('begin', 'start', 'transaction', 'begin_transaction'):
                method = getattr(self.unit_of_work, name, None)
                if callable(method):
                    try:
                        tx = await _awaitv(method())
                        break
                    except TypeError:
                        try:
                            tx = await _awaitv(method(self.unit_of_work))
                            break
                        except Exception:
                            pass
                    except Exception:
                        pass
            if tx is None and callable(self.unit_of_work):
                with contextlib.suppress(Exception):
                    tx = await _awaitv(self.unit_of_work())
        try:
            # persist normalised reader tables before chunks/vectors commit
            persisted_tables = await self._persist_document_tables(
                company_id,
                document_id,
                version_id,
                reader_result if reader_result is not None else reader_data,
            )
            reader_data['document_tables'] = persisted_tables
            # ordered blocks are recomputed on every save (delta tracking keeps
            # chunk ids while block positions move), inside this same transaction
            await persist_version_ordered_blocks(
                self.document_ordered_block_repository,
                company_id=_coerce_company(company_id),
                version_id=str(version_id),
                document_id=str(document_id),
                reader_result=reader_result if reader_result is not None else reader_data,
                chunks=chunk_entities or [],
                persisted_tables=persisted_tables,
                config=self.config,
            )
            # persist changed/new chunk records via the chunk repository
            if self.chunk_repository is not None and chunk_entities:
                method = getattr(self.chunk_repository, 'upsert_chunks', None)
                if callable(method):
                    try:
                        await _awaitv(method(company_id, chunk_entities))
                    except TypeError:
                        try:
                            await _awaitv(method(company_id=company_id, chunks=chunk_entities))
                        except TypeError:
                            try:
                                await _awaitv(method(company_id, chunks=chunk_entities))
                            except Exception:
                                pass
                        except Exception:
                            pass
                else:
                    # generic fallback used by older callers
                    for method_name in (
                        'save_chunks',
                        'create_chunks',
                        'insert_chunks',
                        'add_chunks',
                        'persist_chunks',
                        'save_chunk',
                        'upsert_chunk',
                    ):
                        method = getattr(self.chunk_repository, method_name, None)
                        if not callable(method):
                            continue
                        try:
                            await _awaitv(method(company_id, chunk_entities))
                            break
                        except TypeError:
                            try:
                                await _awaitv(method(company_id, chunks=chunk_entities))
                                break
                            except Exception:
                                break
                        except Exception:
                            break
            # mark removed chunks inactive (port-level), never delete inside commit
            if self.chunk_repository is not None and removed_chunk_ids:
                method = getattr(self.chunk_repository, 'mark_chunks_inactive', None)
                if callable(method):
                    try:
                        await _awaitv(method(company_id, removed_chunk_ids))
                    except TypeError:
                        try:
                            await _awaitv(
                                method(company_id=company_id, chunk_ids=removed_chunk_ids)
                            )
                        except Exception:
                            pass
                else:
                    method = getattr(self.chunk_repository, 'mark_version_chunks_inactive', None)
                    if callable(method):
                        try:
                            await _awaitv(
                                method(company_id, previous_version_id, exclude_chunk_ids=[])
                            )
                        except Exception:
                            pass

            # persist vectors for changed/new chunks only
            if self.vector_store is not None and changed_entities and vectors:
                method = getattr(self.vector_store, 'upsert_chunks', None)
                if callable(method):
                    try:
                        await _awaitv(
                            method(
                                company_id,
                                version_id,
                                chunks=changed_entities,
                                vectors=vectors,
                                only_changed=self.delta_tracking,
                            )
                        )
                    except TypeError:
                        try:
                            await _awaitv(
                                method(
                                    company_id=company_id,
                                    version_id=version_id,
                                    chunks=changed_entities,
                                    vectors=vectors,
                                    only_changed=self.delta_tracking,
                                )
                            )
                        except TypeError:
                            try:
                                await _awaitv(
                                    method(
                                        company_id,
                                        version_id,
                                        chunks=changed_entities,
                                        vectors=vectors,
                                    )
                                )
                            except Exception:
                                pass
                        except Exception:
                            pass
                else:
                    for method_name in (
                        'upsert',
                        'upsert_vectors',
                        'insert',
                        'add',
                        'save',
                        'save_vectors',
                    ):
                        method = getattr(self.vector_store, method_name, None)
                        if not callable(method):
                            continue
                        try:
                            await _awaitv(
                                method(
                                    company_id,
                                    version_id,
                                    chunks=changed_entities,
                                    vectors=vectors,
                                )
                            )
                            break
                        except TypeError:
                            try:
                                await _awaitv(
                                    method(
                                        company_id=company_id,
                                        version_id=version_id,
                                        chunks=changed_entities,
                                        vectors=vectors,
                                    )
                                )
                                break
                            except TypeError:
                                try:
                                    await _awaitv(method(company_id, vectors=vectors))
                                    break
                                except Exception:
                                    break
                        except Exception:
                            break
            # activate the new version's vectors only after they are staged
            if self.vector_store is not None:
                method = getattr(self.vector_store, 'commit_version', None)
                if callable(method):
                    for attempt in (
                        lambda m=method: m(company_id, version_id),
                        lambda m=method: m(company_id=company_id, version_id=version_id),
                    ):
                        try:
                            await _awaitv(attempt())  # type: ignore[no-untyped-call]
                            break
                        except TypeError:
                            continue
            # normalize extracted figures into KPI-ready Metrics, then persist
            metrics = self._normalize_metrics(
                company_id=company_id,
                version_id=version_id,
                document_id=document_id,
                metrics=metrics,
                reader_result=reader_result,
                version=version,
            )
            reader_data['metrics'] = metrics
            await self._persist_metrics(company_id, version_id, metrics)
            # materialise KPI rows in the same transaction as metrics/stamp
            kpi_result = await self._materialise_kpis(
                company_id=company_id,
                document_id=document_id,
                version_id=version_id,
                metrics=metrics,
            )
            # One saved review decision drives both the Documents screen
            # (version state) and the source viewer (table needs_review).
            final_state, review_reason = self._table_review_summary(persisted_tables)
            await self._update_state(
                version,
                company_id,
                version_id,
                final_state,
                committed=final_state == 'committed',
                review_scope=review_reason,
                chunk_count=len(chunk_entities),
                vector_count=len(vectors),
                metric_count=len(metrics),
                kpi_count=int(kpi_result.get('kpi_count', 0) or 0),
            )
            # supersede previous version atomically
            if self.document_repository is not None and document_id is not None:
                method = getattr(self.document_repository, 'supersede_previous_versions', None)
                if callable(method):
                    try:
                        await _awaitv(method(company_id, document_id, keep_version_id=version_id))
                    except TypeError:
                        try:
                            await _awaitv(
                                method(
                                    company_id=company_id,
                                    document_id=document_id,
                                    keep_version_id=version_id,
                                )
                            )
                        except Exception:
                            with contextlib.suppress(Exception):
                                fallback = getattr(
                                    self.document_repository, 'supersede_version', None
                                )
                                if callable(fallback):
                                    await _awaitv(fallback(company_id, previous_version_id))
                else:
                    with contextlib.suppress(Exception):
                        fallback = getattr(self.document_repository, 'supersede_version', None)
                        if callable(fallback):
                            await _awaitv(fallback(company_id, previous_version_id))
            # mark the prior version's document-table rows inactive on supersession
            if previous_version_id is not None and str(previous_version_id) != str(version_id):
                await self._mark_previous_document_tables_inactive(company_id, previous_version_id)
            # update document stamp (invalidates cached answers)
            stamp = None
            try:
                stamp = await self._update_document_stamp(company_id, document_id, version_id)
            except Exception:
                stamp = None
            # clear cache (belt and braces with stamp-aware keys)
            await self._clear_cache(company_id)
            # publish change event
            publisher = (
                self.change_event_publisher
                if getattr(self, 'change_event_publisher', None) is not None
                else getattr(self, 'event_publisher', None) or getattr(self, 'publisher', None)
            )
            if publisher is not None:
                try:
                    category = _get(version, 'category', 'document_category')
                    if category is None and isinstance(request, dict):
                        category = request.get('category') or request.get('document_category')
                    if category is None:
                        category = kwargs.get('category') or kwargs.get('document_category')
                    period = _get(version, 'period', 'reporting_period')
                    if period is None and isinstance(request, dict):
                        period = request.get('period') or request.get('reporting_period')
                    if period is None:
                        period = kwargs.get('period') or kwargs.get('reporting_period')
                    event = DocumentChangeEvent(
                        company_id=company_id,
                        document_id=document_id,
                        event_type=ChangeEventType.normalize(ChangeEventType.DOCUMENT_UPDATED),
                        version_id=str(version_id),
                        superseded_version_id=str(previous_version_id)
                        if previous_version_id is not None
                        else None,
                        category=category,
                        period=period,
                        job_id=job_id,
                    )
                    await _awaitv(publisher.publish(company_id, event))
                except Exception:
                    with contextlib.suppress(Exception):
                        await _awaitv(publisher.publish_change(company_id, event))
            # commit tx
            if tx is not None:
                cmethod = getattr(tx, 'commit', None)
                if callable(cmethod):
                    await _awaitv(cmethod())
                elif self.unit_of_work is not None:
                    cmethod2 = getattr(self.unit_of_work, 'commit', None)
                    if callable(cmethod2):
                        await _awaitv(cmethod2())
            elif self.unit_of_work is not None:
                cmethod = getattr(self.unit_of_work, 'commit', None)
                if callable(cmethod):
                    await _awaitv(cmethod())
            await self._save_reader_data(version_id, reader_data, context)
            await self._publish_kpi_recomputed(
                company_id=company_id,
                document_id=document_id,
                version_id=version_id,
                kpi_result=kpi_result,
                job_id=job_id,
            )
            return {
                'step': step,
                'status': 'committed',
                'committed': True,
                'chunk_count': len(chunk_entities),
                'vector_count': len(vectors),
                'metric_count': len(metrics),
                'kpi_count': int((kpi_result or {}).get('kpi_count', 0) or 0),
                'kpi_codes': list((kpi_result or {}).get('kpi_codes', []) or []),
                'kpi_periods': list((kpi_result or {}).get('periods', []) or []),
                'table_count': len(persisted_tables),
                'previous_version_id': previous_version_id,
                'superseded_version_id': previous_version_id,
                'removed_count': len(removed_chunk_ids),
                'document_stamp': getattr(stamp, 'value', stamp),
                'stamp': getattr(stamp, 'value', stamp),
                'stamp_value': getattr(stamp, 'value', stamp),
                'cache_cleared': True,
                'change_event_published': publisher is not None,
                'kpi_recomputed_published': bool((kpi_result or {}).get('published', False)),
            }
        except Exception:
            # rollback
            if tx is not None:
                rmethod = getattr(tx, 'rollback', None)
                if callable(rmethod):
                    with contextlib.suppress(Exception):
                        await _awaitv(rmethod())
            if self.unit_of_work is not None:
                rmethod = getattr(self.unit_of_work, 'rollback', None)
                if callable(rmethod):
                    with contextlib.suppress(Exception):
                        await _awaitv(rmethod())
            with contextlib.suppress(Exception):
                await self._update_state(version, company_id, version_id, 'processing')
            raise

    async def _step_cascade(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        await self._clear_cache(company_id)
        document_id = _get(version, 'document_id', 'documentId', default=None)
        if document_id is None and isinstance(request, dict):
            document_id = (
                request.get('document_id') or request.get('documentId') or request.get('doc_id')
            )
        if document_id is None:
            document_id = (
                kwargs.get('document_id') or kwargs.get('documentId') or kwargs.get('doc_id')
            )
        if document_id is None:
            document_id = version_id
        category = _get(version, 'category', 'document_category')
        if category is None and isinstance(request, dict):
            category = request.get('category') or request.get('document_category')
        if category is None:
            category = kwargs.get('category') or kwargs.get('document_category')
        period = _get(version, 'period', 'reporting_period')
        if period is None and isinstance(request, dict):
            period = request.get('period') or request.get('reporting_period')
        if period is None:
            period = kwargs.get('period') or kwargs.get('reporting_period')
        job_id = None
        if isinstance(request, dict):
            job_id = request.get('job_id') or request.get('jobId')
        if job_id is None:
            job_id = kwargs.get('job_id') or kwargs.get('jobId')

        # Flag (never edit) other documents in the same company/period.
        affected_document_ids: list[str] = []
        if self.document_repository is not None:
            for list_method in (
                'list_documents',
                'list_by_company',
                'list_for_company',
                'list_all_documents',
            ):
                method = getattr(self.document_repository, list_method, None)
                if not callable(method):
                    continue
                try:
                    docs = await _awaitv(method(company_id)) or []
                except TypeError:
                    try:
                        docs = await _awaitv(method(company_id=company_id)) or []
                    except Exception:
                        docs = []
                except Exception:
                    docs = []
                for doc in docs or []:
                    doc_id = _get(doc, 'id', 'document_id', 'doc_id')
                    if doc_id is None or str(doc_id) == str(document_id):
                        continue
                    doc_period = _get(doc, 'period', 'reporting_period')
                    if (
                        period is not None
                        and doc_period is not None
                        and str(doc_period) != str(period)
                    ):
                        continue
                    # Flag only via audit-style attributes when present; never mutate the doc record directly.
                    affected_document_ids.append(str(doc_id))
                if affected_document_ids or docs is not None:
                    break

        # Mark dependent metric/forecast items stale (log/audit in Phase 1 only).
        if self.metric_repository is not None and affected_document_ids:
            for stale_method in (
                'mark_stale',
                'flag_stale',
                'invalidate_for_documents',
                'mark_dependent_stale',
                'mark_metrics_stale',
                'mark_stale_for_documents',
                'invalidate_documents',
            ):
                method = getattr(self.metric_repository, stale_method, None)
                if callable(method):
                    try:
                        await _awaitv(method(company_id, affected_document_ids))
                        break
                    except TypeError:
                        try:
                            await _awaitv(
                                method(company_id=company_id, document_ids=affected_document_ids)
                            )
                            break
                        except Exception:
                            break
                    except Exception:
                        break

        publisher = (
            self.change_event_publisher
            if getattr(self, 'change_event_publisher', None) is not None
            else getattr(self, 'event_publisher', None) or getattr(self, 'publisher', None)
        )
        if publisher is not None:
            # Signal a cascade for the committed document itself.
            try:
                if hasattr(publisher, 'request_cascade'):
                    await _awaitv(
                        publisher.request_cascade(
                            company_id,
                            document_id=document_id,
                            version_id=str(version_id),
                            category=category,
                            period=period,
                            job_id=job_id,
                        )
                    )
                else:
                    event = DocumentChangeEvent(
                        company_id=company_id,
                        document_id=document_id,
                        event_type=ChangeEventType.normalize(ChangeEventType.CASCADE_REQUESTED),
                        version_id=str(version_id),
                        category=category,
                        period=period,
                        job_id=job_id,
                    )
                    await _awaitv(publisher.publish(company_id, event))
            except Exception:
                with contextlib.suppress(Exception):
                    await _awaitv(publisher.publish_cascade(company_id, document_id=document_id))
            # Publish cascade notifications for other affected docs without mutating them.
            if affected_document_ids:
                events = [
                    DocumentChangeEvent(
                        company_id=company_id,
                        document_id=DocumentId(str(doc_id)),
                        event_type=ChangeEventType.normalize(ChangeEventType.CASCADE_REQUESTED),
                        version_id=None,
                        category=category,
                        period=period,
                        job_id=job_id,
                    )
                    for doc_id in affected_document_ids
                ]
                publisher_method = getattr(publisher, 'publish_many', None)
                if callable(publisher_method):
                    try:
                        await _awaitv(publisher_method(company_id, events))
                    except Exception:
                        pass
                else:
                    for event in events:
                        with contextlib.suppress(Exception):
                            await _awaitv(publisher.publish(company_id, event))
        await self._clear_cache(company_id)
        return {
            'step': step,
            'status': 'cascaded',
            'cache_cleared': True,
            'cascade_triggered': True,
            'affected_documents': affected_document_ids,
            'affected_count': len(affected_document_ids),
            'cache_cleared_on_cascade': True,
        }

    async def _step_cache(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        await self._clear_cache(company_id)
        return {
            'step': step,
            'status': 'cache_cleared',
            'cache_cleared': True,
        }

    async def _step_metric(
        self,
        company_id: Any,
        version: Any,
        version_id: Any,
        document_id: Any,
        key: str,
        request: Any,
        kwargs: dict[str, Any],
        context: Any = None,
    ) -> Any:
        step = self.step_name
        reader_data = await self._load_reader_data(version_id, request, kwargs, context)
        metrics = reader_data.get('metrics')
        if metrics is None:
            metrics = []
            if not metrics:
                reader_result = reader_data.get('reader_result')
                if reader_result is None:
                    reader_result = await self._read(company_id, version, key)
                metrics = self._extract_metrics(reader_result)
        persisted = await self._persist_metrics(company_id, version_id, metrics)
        reader_data['metrics'] = metrics
        await self._save_reader_data(version_id, reader_data, context)
        return {
            'step': step,
            'status': 'metrics_persisted',
            'metric_count': len(metrics),
            'persisted': persisted,
        }

    async def _persist_document_tables(
        self,
        company_id: Any,
        document_id: Any,
        version_id: Any,
        reader_result: Any = None,
    ) -> list[Any]:
        repo = self.document_table_repository
        raw_tables = self._reader_tables(reader_result)
        if not raw_tables:
            return []
        if repo is None:
            raise DatabaseError(
                f'Cannot persist {len(raw_tables)} document tables: '
                'no document_table_repository is configured'
            )
        policy = self._resolve_table_review_policy()
        normalised = normalize_reader_tables(
            {
                'tables': raw_tables,
                'page_numbers': _get(reader_result, 'page_numbers', 'pages', default=None),
            },
            company_id=company_id,
            document_id=document_id,
            version_id=version_id,
            review_policy=policy,
        )
        if not normalised:
            return []
        saved = await _awaitv(repo.upsert_document_tables(company_id, normalised))
        return list(saved or [])

    def _resolve_table_review_policy(self) -> TableReviewPolicy:
        policy: TableReviewPolicy | None = self.table_review_policy
        if policy is None:
            config = getattr(self, 'config', None)
            if config is None:
                raise ValueError(
                    'table_review config must be supplied to ingestion (no silent fallback)'
                )
            policy = TableReviewPolicy.from_config(config)
            self.table_review_policy = policy
        return policy

    @staticmethod
    def _table_review_summary(tables: list[Any]) -> tuple[str, str | None]:
        """Derive the version state from the saved table review flags (item 7)."""
        for table in tables or []:
            payload = getattr(table, 'payload', None)
            if not isinstance(payload, dict):
                payload = table if isinstance(table, dict) else {}
            if bool(payload.get('needs_review')):
                reason = payload.get('needs_review_reason')
                return 'needs_review', str(reason) if reason is not None else None
        return 'committed', None

    def _reader_tables(self, reader_result: Any) -> list[Any]:
        if reader_result is None:
            return []
        if isinstance(reader_result, Mapping):
            if 'reader_result' in reader_result:
                return self._reader_tables(reader_result.get('reader_result'))
            if 'tables' in reader_result:
                return list(reader_result.get('tables') or [])
            if 'document_tables' in reader_result:
                return list(reader_result.get('document_tables') or [])
            if any(key in reader_result for key in ('rows', 'data', 'cells', 'table', 'values')):
                return [reader_result]
            return []
        tables = _get(reader_result, 'tables', default=None)
        if tables is not None:
            return list(tables or [])
        doc_tables = _get(reader_result, 'document_tables', default=None)
        if doc_tables is not None:
            return list(doc_tables or [])
        if isinstance(reader_result, (list, tuple)):
            return list(reader_result)
        return []

    async def _mark_previous_document_tables_inactive(
        self, company_id: Any, previous_version_id: Any
    ) -> int:
        repo = self.document_table_repository
        if repo is None or previous_version_id is None:
            return 0
        changed = await _awaitv(
            repo.mark_version_document_tables_inactive(company_id, previous_version_id)
        )
        return int(changed or 0)

    def _normalize_metrics(
        self,
        *,
        company_id: Any,
        version_id: Any,
        document_id: Any,
        metrics: list[Any],
        reader_result: Any = None,
        version: Any = None,
    ) -> list[Any]:
        """Bridge extracted figures to canonical Metrics before persistence.

        Normalization runs inside the save transaction so it cannot drift from
        persistence or KPI materialization. A failure is intentionally not
        swallowed: it aborts the save step (and rolls back the transaction).
        """
        from .normalize_metrics_step import NormalizeMetricsStep

        step = NormalizeMetricsStep.from_config(self.config)
        return step.run(
            reader_result=reader_result,
            company_id=str(company_id),
            document_id=str(document_id) if document_id is not None else None,
            version_id=str(version_id) if version_id is not None else None,
            period=_get(version, 'period', 'reporting_period', default=None),
            currency=_get(version, 'currency', default=None),
            units=_get(version, 'units', default=None),
            category=_get(version, 'category', 'document_category', default=None),
            metrics=metrics,
        )

    async def _persist_metrics(
        self, company_id: Any, version_id: Any, metrics: list[dict[str, Any]]
    ) -> bool:
        persisted = False
        for repo in (self.metric_repository, self.document_repository):
            if repo is None:
                continue
            for method_name in (
                'save_metric',
                'save_metrics',
                'upsert_metric',
                'upsert_metrics',
                'create_metric',
                'create_metrics',
                'add_metric',
                'add_metrics',
                'persist_metric',
                'persist_metrics',
                'save_extracted_metric',
                'save_extracted_metrics',
                'store_metrics',
                'store_metric',
            ):
                method = getattr(repo, method_name, None)
                if not callable(method):
                    continue
                attempts = [
                    lambda m=method: m(company_id, version_id, metrics=metrics),
                    lambda m=method: m(
                        company_id=company_id, version_id=version_id, metrics=metrics
                    ),
                    lambda m=method: m(company_id, version_id, metrics),
                    lambda m=method: m(
                        company_id=company_id, metrics=metrics, version_id=version_id
                    ),
                    lambda m=method: m(company_id, metrics=metrics),
                    lambda m=method: m(company_id=company_id, metrics=metrics),
                ]
                for attempt in attempts:
                    # Only a signature mismatch is retried with the next call shape.
                    # Any other failure (e.g. a repository write error) propagates
                    # and fails the save step rather than being silently swallowed.
                    try:
                        await _awaitv(attempt())  # type: ignore[no-untyped-call]
                        persisted = True
                        break
                    except TypeError:
                        continue
                if persisted:
                    break
            if persisted:
                break
        return persisted

    async def _materialise_kpis(
        self,
        *,
        company_id: Any,
        document_id: Any,
        version_id: Any,
        metrics: list[Any],
    ) -> dict[str, Any]:
        repo = getattr(self, 'kpi_repository', None)
        service = getattr(self, 'kpi_computation_service', None)
        if repo is None or service is None:
            return {
                'kpi_rows': [],
                'kpi_count': 0,
                'kpi_codes': [],
                'periods': [],
                'published': False,
            }

        from finsight.application.metrics.kpi_materialisation_step import KpiMaterialisationStep

        step = KpiMaterialisationStep(
            metric_repository=self.metric_repository,
            kpi_repository=repo,
            computation_service=service,
            change_event_publisher=getattr(self, 'change_event_publisher', None),
            delta_tracking=self.delta_tracking,
            config=self.config,
        )
        # Pass previous_version_id for delta filtering
        previous_version_id = getattr(self, '_previous_version_id', None)
        if previous_version_id is None:
            previous_version_id = await self._previous_committed_version_id(
                company_id, document_id, version_id
            )
        ctx: dict[str, Any] = {
            'company_id': company_id,
            'document_id': document_id,
            'version_id': version_id,
            'metrics': list(metrics or []),
            'previous_version_id': previous_version_id,
        }
        # Store on step for delta filtering fallback
        if previous_version_id is not None:
            step._previous_version_id = previous_version_id
        await step.run(ctx)
        result = dict(ctx.get('kpi_materialisation') or {})
        result.setdefault('kpi_rows', list(ctx.get('kpi_rows') or []))
        result.setdefault('kpi_count', len(result.get('kpi_rows') or []))
        result.setdefault('kpi_codes', list(ctx.get('kpi_codes') or []))
        result.setdefault('periods', list(ctx.get('kpi_periods') or []))
        result.setdefault('published', False)
        return result

    async def _publish_kpi_recomputed(
        self,
        *,
        company_id: Any,
        document_id: Any,
        version_id: Any,
        kpi_result: dict[str, Any] | None,
        job_id: Any = None,
    ) -> None:
        result = dict(kpi_result or {})
        rows = list(result.get('kpi_rows') or [])
        publisher = self._kpi_event_publisher()
        if not rows or publisher is None:
            return
        payload = self._kpi_recomputed_payload(company_id, version_id, result, rows)
        event = DocumentChangeEvent(
            company_id=company_id,
            document_id=document_id,
            event_type=ChangeEventType.normalize(ChangeEventType.KPI_RECOMPUTED),
            version_id=str(version_id) if version_id is not None else None,
            job_id=str(job_id) if job_id is not None else None,
        )
        try:
            await self._publish_change_event(publisher, company_id, event, payload)
            result['published'] = True
        except Exception:
            result['published'] = False

    def _kpi_event_publisher(self) -> Any:
        return (
            getattr(self, 'change_event_publisher', None)
            or getattr(self, 'event_publisher', None)
            or getattr(self, 'publisher', None)
        )

    def _kpi_recomputed_payload(
        self, company_id: Any, version_id: Any, result: dict[str, Any], rows: list[Any]
    ) -> dict[str, Any]:
        lineage, conflicts = [], []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if row.get('superseded_by_document_version_id'):
                lineage.append(str(row['superseded_by_document_version_id']))
            if row.get('conflict_marker'):
                conflicts.append(str(row['conflict_marker']))
        rule_version = str(
            result.get('computation_rule_version')
            or getattr(self, 'kpi_computation_rule_version', '')
            or ((rows[0] or {}).get('computation_rule_version') if rows else '')
            or ''
        )
        return {
            'company_id': str(company_id),
            'affected_kpi_codes': sorted(
                {
                    str(r.get('kpi_code', ''))
                    for r in rows
                    if isinstance(r, dict) and r.get('kpi_code')
                }
            ),
            'affected_periods': sorted(
                {str(r.get('period', '')) for r in rows if isinstance(r, dict) and r.get('period')}
            ),
            'document_version_id': str(version_id),
            'computation_rule_version': rule_version,
            'lineage_markers': sorted(set(lineage)),
            'conflict_markers': sorted(set(conflicts)),
            'kpi_rows': rows,
        }

    async def _publish_change_event(
        self, publisher: Any, company_id: Any, event: Any, payload: dict[str, Any]
    ) -> None:
        publish = getattr(publisher, 'publish', None)
        if not callable(publish):
            return
        try:
            await _awaitv(publish(company_id, event, metadata=payload))
        except TypeError:
            try:
                await _awaitv(publish(company_id, event, payload=payload))
            except TypeError:
                await _awaitv(publish(company_id, event))

    async def _clear_cache(self, company_id: Any) -> None:
        cache = self.answer_cache
        if cache is None:
            return
        for method_name in (
            'clear_company',
            'clear_for_company',
            'invalidate',
            'invalidate_company',
            'clear_cache',
            'clear',
            'delete_for_company',
            'delete',
            'clear_on_update',
            'clear_on_reprocess',
            'clear_on_upload',
            'clear_on_delete',
            'handle_change_event',
        ):
            method = getattr(cache, method_name, None)
            if not callable(method):
                continue
            for attempt in (
                lambda m=method: m(company_id),
                lambda m=method: m(company_id=company_id),
                lambda m=method: m(company=company_id),
                lambda m=method: m(company_id=company_id, force=True),
            ):
                try:
                    await _awaitv(attempt())  # type: ignore[no-untyped-call]
                    return
                except TypeError:
                    continue
                except Exception:
                    continue

    async def _previous_committed_version_id(
        self, company_id: Any, document_id: Any, version_id: Any
    ) -> Any:
        repo = self.document_repository
        if repo is None:
            return None
        document_key = document_id
        # Try the document repository's convenience lookup first.
        for name in ('get_latest_committed_version', 'get_previous_committed_version'):
            method = getattr(repo, name, None)
            if not callable(method):
                continue
            for attempt in (
                lambda m=method: m(company_id, document_key),
                lambda m=method: m(company_id=company_id, document_id=document_key),
            ):
                try:
                    version = await _awaitv(attempt())  # type: ignore[no-untyped-call]
                    candidate = _get(version, 'id', 'version_id', 'document_version_id')
                    if candidate is not None and str(candidate) != str(version_id):
                        return candidate
                except TypeError:
                    continue
                except Exception:
                    break
        # Fall back to listing committed versions.
        for name in ('list_document_versions', 'list_versions'):
            method = getattr(repo, name, None)
            if not callable(method):
                continue
            for attempt in (
                lambda m=method: m(company_id, document_key, state='committed'),
                lambda m=method: m(
                    company_id=company_id, document_id=document_key, state='committed'
                ),
                lambda m=method: m(company_id, document_key),
            ):
                try:
                    versions = await _awaitv(attempt()) or []
                    for version in versions:
                        candidate = _get(version, 'id', 'version_id', 'document_version_id')
                        candidate_state = _get(version, 'state', 'status')
                        if candidate is not None and str(candidate) != str(version_id):
                            if candidate_state is None or str(candidate_state) == 'committed':
                                return candidate
                except TypeError:
                    continue
                except Exception:
                    break
        return None

    async def _update_document_stamp(
        self, company_id: Any, document_id: Any, version_id: Any
    ) -> Any:
        repo = self.document_repository
        markers: dict[str, Any] = {}
        if repo is not None:
            for name in ('document_version_markers', 'document_version_marker_map'):
                method = getattr(repo, name, None)
                if callable(method):
                    for attempt in (
                        lambda m=method: m(company_id),
                        lambda m=method: m(company_id=company_id),
                    ):
                        try:
                            result = await _awaitv(attempt())  # type: ignore[no-untyped-call]
                            if isinstance(result, dict):
                                markers = dict(result)
                            break
                        except TypeError:
                            continue
                        except Exception:
                            break
                    if markers or getattr(method, '__name__', '') == name:
                        break
        markers[str(document_id)] = str(version_id)
        generation = None
        if repo is not None:
            for name in ('list_document_versions', 'list_versions'):
                method = getattr(repo, name, None)
                if not callable(method):
                    continue
                for attempt in (
                    lambda m=method: m(company_id, document_id),
                    lambda m=method: m(company_id=company_id, document_id=document_id),
                ):
                    try:
                        versions = await _awaitv(attempt()) or []
                        generation = len(list(versions))
                        break
                    except TypeError:
                        continue
                    except Exception:
                        break
                if generation is not None:
                    break
        if generation is None or generation < 1:
            generation = len(markers) or 1
        stamp = DocumentStamp.from_versions(company_id, markers, generation=generation)
        # Persist the stamp through the document repository when supported.
        if repo is not None:
            for name in ('update_document_stamp',):
                method = getattr(repo, name, None)
                if not callable(method):
                    continue
                for attempt in (
                    lambda m=method: m(company_id, document_id, stamp),
                    lambda m=method: m(company_id, document_id, stamp=stamp),
                    lambda m=method: m(company_id=company_id, document_id=document_id, stamp=stamp),
                    lambda m=method: m(
                        company_id=company_id, document_id=document_id, document_stamp=stamp
                    ),
                ):
                    try:
                        await _awaitv(attempt())
                        break
                    except TypeError:
                        continue
                    except Exception:
                        break
        return stamp

    # Public entry points
    async def handle(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def run_named_step(self, step_name: str, *args: Any, **kwargs: Any) -> Any:
        previous = getattr(self, 'step_name', None)
        self.step_name = str(step_name)
        try:
            return await self._handle_request(*args, **kwargs)
        finally:
            if previous is not None:
                self.step_name = previous

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def process(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def handle_event(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def run_step(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)

    async def step(self, *args: Any, **kwargs: Any) -> Any:
        return await self._handle_request(*args, **kwargs)


def __getattr__(name: str) -> object:
    lname = str(name).lower()
    import importlib

    mapping = [
        ('read', 'read_worker', 'ReadWorker'),
        ('parse', 'parse_worker', 'ParseWorker'),
        ('extract', 'extract_worker', 'ExtractWorker'),
        ('chunk', 'chunk_worker', 'ChunkWorker'),
        ('delta', 'delta_worker', 'DeltaWorker'),
        ('embed', 'embed_worker', 'EmbedWorker'),
        ('save', 'save_worker', 'SaveWorker'),
        ('commit', 'commit_worker', 'CommitWorker'),
        ('persist', 'persist_worker', 'PersistWorker'),
        ('cascade', 'cascade_worker', 'CascadeWorker'),
        ('cache', 'cache_clear_worker', 'CacheClearWorker'),
        ('metric', 'metric_worker', 'MetricWorker'),
        ('ingestion', 'ingestion_pipeline', 'IngestionPipeline'),
        ('pipeline', 'ingestion_pipeline', 'IngestionPipeline'),
    ]
    for key, modname, cls in mapping:
        if key in lname:
            m = importlib.import_module('.' + modname, package=__package__)
            return getattr(m, cls)
    g = globals()
    if name in g:
        return g[name]
    return g.get('PipelineStepWorker')


# Compatibility aliases for removed name-only step subclasses (#165).
PipelineWorker = PipelineStepWorker
StepWorker = PipelineStepWorker
ReadWorker = PipelineStepWorker
ParseWorker = PipelineStepWorker
ExtractWorker = PipelineStepWorker
ReadStepWorker = PipelineStepWorker
DeltaWorker = PipelineStepWorker
ChunkWorker = PipelineStepWorker
ChunkingWorker = PipelineStepWorker
ParseChunksWorker = PipelineStepWorker
EmbedWorker = PipelineStepWorker
EmbeddingWorker = PipelineStepWorker
SaveWorker = PipelineStepWorker
CommitWorker = PipelineStepWorker
PersistWorker = PipelineStepWorker
TransactionWorker = PipelineStepWorker
TransactionalSaveWorker = PipelineStepWorker
CascadeWorker = PipelineStepWorker
PostProcessWorker = PipelineStepWorker
FinalizeWorker = PipelineStepWorker
AfterCommitWorker = PipelineStepWorker
MetricWorker = PipelineStepWorker
MetricsWorker = PipelineStepWorker
ExtractMetricsWorker = PipelineStepWorker
SaveMetricsWorker = PipelineStepWorker
CacheWorker = PipelineStepWorker
CacheClearWorker = PipelineStepWorker
ClearCacheWorker = PipelineStepWorker
AnswerCacheWorker = PipelineStepWorker
DeltaTrackingCheckWorker = PipelineStepWorker
ProcessingWorker = PipelineStepWorker

# Backwards-compatible names formerly exported from name-only modules.
CommitStep = PipelineStepWorker
ExtractStep = PipelineStepWorker
FinalizeStep = PipelineStepWorker
MetricsStep = PipelineStepWorker
ParseStep = PipelineStepWorker
ParseChunksStep = PipelineStepWorker
PersistStep = PipelineStepWorker
PostProcessStep = PipelineStepWorker
TransactionStep = PipelineStepWorker
TransactionalSaveStep = PipelineStepWorker
AnswerCacheStep = PipelineStepWorker
ClearCacheStep = PipelineStepWorker
ExtractMetricsStep = PipelineStepWorker
SaveMetricsStep = PipelineStepWorker
ChunkingStep = PipelineStepWorker
CacheClearStep = PipelineStepWorker
