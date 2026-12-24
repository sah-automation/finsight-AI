"""Collect the active switch values from a loaded config.

Config Switch Guide rule 8 requires every active switch value to be visible at
startup and on every trace. The flat ``switches`` section covers most choices,
but several switches live in feature sections (``question_flow``, ``models``,
``database`` and so on). This module is the single place that assembles the
complete, redacted set of switch values for logs and span attributes.

Only switch fields are collected. Credentials, identifiers and content fields
are deliberately never included.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from typing import Any

# Flat switch section: collect every field. All other sections use an explicit
# allow-list so secrets and content never leak into telemetry.
_SWITCH_FIELDS: dict[str, tuple[str, ...]] = {
    'database': (
        'engine',
        'min_capacity_acu',
        'auto_pause_minutes',
        'connect_retry_attempts',
        'connect_retry_wait_seconds',
        'show_waking_message',
        'rds_proxy_enabled',
        'rds_proxy_max_connections_percent',
        'standby_reader_enabled',
    ),
    'traffic': (
        'lambda_reserved_concurrency',
        'ingestion_max_concurrency',
        'db_connections_per_request',
        'db_pool_size_per_function',
        'db_pool_timeout_seconds',
        'aurora_max_capacity_acu',
    ),
    'protection': ('waf_enabled', 'api_rate_limit_per_second', 'api_burst_limit'),
    'encryption': ('key_mode', 'kms_key_alias'),
    'table_review': (
        'unit_price_terms',
        'quantity_terms',
        'iso_currency_codes',
    ),
    'documents': (
        'reader',
        'scan_reader',
        'table_reader',
        'categories',
        'upload_types',
        'delta_tracking',
        'duplicate_check',
        'version_retention_days',
        'deleted_retention_days',
        'source_viewer_max_table_rows',
        'ordered_blocks_reprocess_complete',
    ),
    'ingestion': (
        'virus_scan_enabled',
        'page_router_enabled',
        'format_routing_enabled',
        'chunk_strategy',
        'child_chunk_tokens',
        'parent_mode',
        'max_parent_tokens',
        'llm_context_categories',
        'required_metadata',
    ),
    'lambda_': (
        'snapstart_enabled',
        'keep_warm_ping',
        'weekly_republish',
        'question_provisioned_concurrency',
    ),
    'models': (
        'failover_on',
        'timeout_seconds',
        'first_token_timeout_seconds',
        'backup_request_enabled',
        'backup_request_after_seconds',
        'prompt_cache_enabled',
        'max_output_tokens',
        'monthly_budget_per_company',
        'region',
        'answer.primary',
        'answer.primary_fallbacks',
        'answer.cheap',
        'answer.cheap_fallbacks',
        'embedding.primary',
        'embedding.version',
        'embedding.dimensions',
        'embedding.retry_attempts',
        'embedding.retry_wait_seconds',
        'rerank.primary',
        'rerank.timeout_ms',
        'rerank.on_failure',
    ),
    'cache': ('answer_enabled', 'clear_on_upload', 'ttl_seconds'),
    'question_flow': (
        'first_word_timeout_seconds',
        'max_wait_seconds',
        'evidence_threshold',
        'structured_blocks_enabled',
        'understand_mode',
        'rules_confidence_min',
        'chunk_token_budget',
    ),
    'retrieval': (
        'reranker',
        'hybrid_search_enabled',
        'vector_weight',
        'keyword_weight',
        'top_k',
        'rerank_top_n',
        'rerank_parallel_batches',
        'evidence_min_score',
        'evidence_min_search_score',
        'evidence_min_chunks',
    ),
    'output_gate': (
        'mode',
        'per_sentence_citation_check',
        'number_check_enabled',
        'block_on_failure',
        'pii_detection_enabled',
        'pii_action',
    ),
    'auth': ('role_cache_seconds', 'refresh_token_days', 'role_cache_seconds_privileged'),
    'edge': ('http3_enabled',),
    'answer_check': ('enabled', 'retry_max', 'retry_time_limit_seconds'),
    'metering': (
        'price_table',
        'shared_cost_split',
        'reconcile_tolerance_percent',
        'monthly_budget_usd',
    ),
    'consistency': (
        'check_interval_seconds',
        'fresh_read_window_seconds',
        'job_max_receive_count',
    ),
    'access': (
        'roles',
        'permissions_file',
        'role_cache_seconds_privileged',
        'users_per_company_max',
        'seat_limit',
    ),
    'scale': (
        'cells',
        'vector_store',
        'ingestion_max_parallel_jobs_per_company',
        'reprocess_max_parallel_companies',
        'queue_priority',
        'queue_max_wait_seconds',
    ),
    'metric_normalization': ('enabled',),
    'word_heading_rule': (
        'max_words',
        'numbering_pattern',
        'bold_only',
        'no_trailing_full_stop',
    ),
}

# Section aliases for dict-shaped configs and alternate field spellings.
_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    'lambda_': ('lambda_', 'lambda'),
}

_SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        'answer',
        'answer_text',
        'api_key',
        'chunk_text',
        'client_id',
        'connection_string',
        'credentials',
        'database_url',
        'document_text',
        'dsn',
        'password',
        'pii',
        'prompt',
        'question',
        'question_text',
        'raw_text',
        'secret',
        'signing_key',
        'token',
        'user_pool_id',
    }
)


def _sensitive(name: str) -> bool:
    return name.lower() in _SENSITIVE_FIELDS


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items() if not _sensitive(str(k))}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return value


def _lookup(obj: Any, path: str) -> tuple[bool, Any]:
    current = obj
    for part in path.split('.'):
        if isinstance(current, Mapping):
            if part not in current:
                return False, None
            current = current[part]
        elif hasattr(current, part):
            current = getattr(current, part)
        else:
            return False, None
    return True, current


def _section(config: Any, name: str) -> Any:
    for candidate in _SECTION_ALIASES.get(name, (name,)):
        if isinstance(config, Mapping):
            if candidate in config:
                return config[candidate]
        elif hasattr(config, candidate):
            return getattr(config, candidate)
    return None


def _collect_flat_switches(config: Any, values: dict[str, Any]) -> None:
    switches = _section(config, 'switches')
    if switches is None:
        return
    if isinstance(switches, Mapping):
        names = [str(key) for key in switches]
    else:
        names = list(getattr(type(switches), 'model_fields', {}))
    for name in names:
        if _sensitive(name):
            continue
        found, value = _lookup(switches, name)
        if found:
            values[name] = _jsonable(value)


def collect_active_switch_values(config: Any) -> dict[str, Any]:
    """Return all active switch values from ``config`` as a redacted dict."""
    values: dict[str, Any] = {}
    if config is None:
        return values
    _collect_flat_switches(config, values)

    for section, fields in _SWITCH_FIELDS.items():
        obj = _section(config, section)
        if obj is None:
            continue
        for field in fields:
            if _sensitive(field.split('.')[-1]):
                continue
            found, value = _lookup(obj, field)
            if found:
                values[f'{section}.{field}'] = _jsonable(value)

    # Every trace carries the source-of-order alongside its switch values.
    if 'ordered_blocks' in values:
        values['order_source'] = values['ordered_blocks']
    # Preserve the legacy flat names used by earlier app factory wiring.
    if 'question_flow.structured_blocks_enabled' in values:
        values['structured_blocks_enabled'] = values['question_flow.structured_blocks_enabled']
    if 'metric_normalization.enabled' in values:
        values['metric_normalization_enabled'] = values['metric_normalization.enabled']
    return values


__all__ = ['collect_active_switch_values']
