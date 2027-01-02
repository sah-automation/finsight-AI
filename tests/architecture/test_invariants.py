# Architecture Invariant Tests
# These tests enforce invariants that static tools cannot express.
# Run with: pytest tests/architecture -v --tb=short -m architecture

from __future__ import annotations

import ast
import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.support.ast_inspection import (
    find_class_defs,
    find_folders_missing_readme,
    find_forbidden_constructor_calls,
    find_function_defs,
    find_methods_without_company_id,
    get_all_imports,
    get_python_files,
    parse_python_file,
)

# ============================================================
# Helpers
# ============================================================

SRC_ROOT = Path(__file__).parent.parent.parent / 'src' / 'finsight'

# Modules that should NOT read environment variables directly
NO_ENV_MODULES = [
    'domain',
    'application',
    'adapters',
    'entrypoints',
    'composition',
]

# Vendor modules that should NOT be imported in domain/application
FORBIDDEN_VENDORS = {
    'boto3',
    'litellm',
    'langchain',
    'langgraph',
    'fastapi',
    'httpx',
    'openai',
    'anthropic',
    'pandas',
    'sqlalchemy',
    'psycopg',
    'asyncpg',
    'redis',
    'aiobotocore',
    'cohere',
    'pdfplumber',
    'pytesseract',
    'docx',
    'openpyxl',
    'tenacity',
    'structlog',
    'opentelemetry',
    'pydantic',
    'email_validator',
    'python_multipart',
}

# Patterns that indicate vendor branching in business code
VENDOR_BRANCHING_PATTERNS = [
    'textract',
    'tesseract',
    'pdfplumber',
    'litellm',
    'bedrock',
    'openai',
    'anthropic',
    'cohere',
]

# Functions/classes that should only be instantiated in composition/adapters
# are defined in tests/support/ast_inspection.py.

# Maximum lines per file/function
MAX_FILE_LINES = 300
MAX_FUNCTION_LINES = 30
MAX_PRIVATE_FUNCTION_LINES = 60  # Ratchet: tighten as private helpers are split.

# Reviewed exceptions for module size. Each entry must include a reason, an
# owner, and a removal condition. Adding an entry without these fields makes
# the size gate fail.
OVERSIZED_FILE_EXCEPTIONS: dict[str, dict[str, str]] = {
    'core/errors/__init__.py': {
        'reason': 'Central error class registry for Phase 1.',
        'owner': 'core platform',
        'removal_condition': 'Split into per-domain error modules when registry exceeds 450 lines.',
    },
    'core/config/models/config.py': {
        'reason': 'Config validation aggregates all cross-section rules for Phase 1.',
        'owner': 'core config',
        'removal_condition': 'Split validation into per-section validators when config model exceeds 320 lines.',
    },
    'adapters/tracing/tracing_adapter.py': {
        'reason': 'Tracing adapter bundles span emission, sanitization and make_span paths.',
        'owner': 'adapters',
        'removal_condition': 'Extract make_span helpers when adapter exceeds 320 lines.',
    },
    'adapters/llm/traced_llm.py': {
        'reason': 'Traced LLM decorator bundles span emission and enrichment for complete/stream calls.',
        'owner': 'adapters',
        'removal_condition': 'Extract span enrichment helpers when decorator exceeds 320 lines.',
    },
    'adapters/embedding/traced_embedding.py': {
        'reason': 'Traced embedding decorator bundles span emission and enrichment for embed calls.',
        'owner': 'adapters',
        'removal_condition': 'Extract span enrichment helpers when decorator exceeds 320 lines.',
    },
    'adapters/rerank/traced_reranker.py': {
        'reason': 'Traced reranker decorator bundles span emission and enrichment for rerank calls.',
        'owner': 'adapters',
        'removal_condition': 'Extract span enrichment helpers when decorator exceeds 320 lines.',
    },
    'adapters/readers/textract_reader.py': {
        'reason': 'Textract adapter bundles sync/async polling and response parsing.',
        'owner': 'adapters',
        'removal_condition': 'Extract polling and parsing helpers once contract tests guard behavior.',
    },
    'adapters/vector_store/neon_pg_vector_write.py': {
        'reason': 'Neon pgvector write adapter implements full VectorWrite contract with in-memory storage.',
        'owner': 'adapters',
        'removal_condition': 'Extract storage helpers when adapter exceeds 320 lines.',
    },
    'adapters/queue/_sqs_queue_misc.py': {
        'reason': 'SQS queue misc bundles client lifecycle, health check, and worker registry.',
        'owner': 'adapters',
        'removal_condition': 'Extract client lifecycle helpers when file exceeds 320 lines.',
    },
    'entrypoints/api/_shared.py': {
        'reason': 'Shared request-normalization helpers extracted from all routers.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helpers by concern in a follow-up to #187.',
    },
    'domain/services/chunk_highlight_service.py': {
        'reason': 'Shared token scoring for chunk and table citation highlights.',
        'owner': 'domain',
        'removal_condition': 'Split table-specific helpers into table_highlight_service when they diverge.',
    },
    'entrypoints/api/ask.py': {
        'reason': 'Collapsed ask router retains legacy normalization helpers after the provider migration.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the router below 300 lines in a follow-up to #187.',
    },
    'entrypoints/api/upload.py': {
        'reason': 'Collapsed upload router retains legacy normalization helpers after the provider migration.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the router below 300 lines in a follow-up to #187.',
    },
    'entrypoints/api/documents.py': {
        'reason': 'Collapsed documents router retains legacy normalization helpers after the provider migration.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the router below 300 lines in a follow-up to #187.',
    },
    'entrypoints/api/source_viewer.py': {
        'reason': 'Collapsed source viewer router keeps helpers in-line pending extraction in ticket 10.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the router below 300 lines in a follow-up to #187.',
    },
    'entrypoints/api/threads.py': {
        'reason': 'Collapsed threads router retains legacy normalization helpers after the provider migration.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the router below 300 lines in a follow-up to #187.',
    },
    'entrypoints/api/feedback.py': {
        'reason': 'Collapsed feedback router retains legacy normalization helpers after the provider migration.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the router below 300 lines in a follow-up to #187.',
    },
    'application/ask_question/ask_question.py': {
        'reason': 'Q&A orchestration retains legacy heavy execution path.',
        'owner': 'application',
        'removal_condition': 'Alias surface removed; split when named-step extraction completes',
    },
    'application/delete_document/delete_document.py': {
        'reason': 'Delete orchestration includes compatibility aliases.',
        'owner': 'application',
        'removal_condition': 'Remove aliases after H20 compatibility window.',
    },
    'application/ingest_document/pipeline_step_worker.py': {
        'reason': 'Pipeline dispatcher shrinks to idempotence gate, state transitions, and routing only.',
        'owner': 'application',
        'removal_condition': 'Delete once all steps are individually reachable via composition.',
    },
    'application/ingest_document/scan_worker.py': {
        'reason': 'Scan worker keeps provider-specific payload helpers.',
        'owner': 'application',
        'removal_condition': 'Move payload helpers into readers adapters.',
    },
    'adapters/storage/s3_storage.py': {
        'reason': 'S3 storage adapter implements presigning, key building, and health checks.',
        'owner': 'adapters',
        'removal_condition': 'Extract health check and key helpers when contract tests cover behavior.',
    },
    'adapters/cache/_answer_cache_operations.py': {
        'reason': 'Answer cache operations bundles get/set/clear/invalidation with format version switching.',
        'owner': 'adapters',
        'removal_condition': 'Extract format version helpers when cache contract tests stabilize.',
    },
    'application/ingest_document/upload_document.py': {
        'reason': 'Upload orchestration keeps broad constructor resolution.',
        'owner': 'application',
        'removal_condition': 'Narrow constructor resolution into typed dependencies.',
    },
    'application/onboarding/create_company.py': {
        'reason': 'Onboarding retains alias and normalization helpers.',
        'owner': 'application',
        'removal_condition': 'Collapse alias helpers after H20.',
    },
    'application/reprocess/reprocess.py': {
        'reason': 'Reprocess orchestration retains helper duplicates.',
        'owner': 'application',
        'removal_condition': 'Share helpers via the ingest application module.',
    },
    'composition/step_deps.py': {
        'reason': 'Declarative step dependency specifications (data, not logic).',
        'owner': 'composition',
        'removal_condition': 'Split when step count exceeds 15.',
    },
    'application/update_document/update_document.py': {
        'reason': 'Update orchestration retains compatibility aliases.',
        'owner': 'application',
        'removal_condition': 'Remove aliases after H20 compatibility window.',
    },
    'composition/composition_container.py': {
        'reason': 'Composition container preserves compatibility exports.',
        'owner': 'composition',
        'removal_condition': 'Collapse exports to canonical builders.',
    },
    'composition/container.py': {
        'reason': 'Composition root is the aggregate resolver and alias surface.',
        'owner': 'composition',
        'removal_condition': 'Move alias block behind explicit compatibility module.',
    },
    'composition/reader_registry.py': {
        'reason': 'Reader registry combines built-in and custom registration paths.',
        'owner': 'composition',
        'removal_condition': 'Extract custom registration strategy.',
    },
    'entrypoints/api/charts.py': {
        'reason': 'Charts router for Phase Two KPI charting aggregates spec validation, data fetch, and response building.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract spec validation and response building when Phase Two API stabilizes.',
    },
    'entrypoints/api/dashboard.py': {
        'reason': 'Dashboard router for Phase Two fingerprints and layouts aggregates fingerprint computation, layout CRUD, and role filtering.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract fingerprint computation and layout persistence when Phase Two API stabilizes.',
    },
    'entrypoints/api/dashboard_response.py': {
        'reason': 'Dashboard response models for Phase Two are co-located for discoverability.',
        'owner': 'entrypoints',
        'removal_condition': 'Split into per-model files when response surface expands beyond 5 types.',
    },
    'entrypoints/api/kpis.py': {
        'reason': 'KPIs router for Phase Two listing aggregates permission check, data fetch, and pagination.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract permission check and pagination when Phase Two API stabilizes.',
    },
    'adapters/repositories/user_repository.py': {
        'reason': 'User repository implements full UserRepository port with in-memory and Postgres paths.',
        'owner': 'adapters',
        'removal_condition': 'Split memory and Postgres implementations when contract tests stabilize.',
    },
    'entrypoints/api/users.py': {
        'reason': 'Users management router for Phase Two Point Six aggregates CRUD, role limits, MFA reset, and invite resend.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract helpers when Phase Two Point Six API stabilizes.',
    },
    'adapters/metering/dynamo_metering_read.py': {
        'reason': 'Metering read adapter implements full MeteringRead port with DynamoDB query, pagination, and aggregation.',
        'owner': 'adapters',
        'removal_condition': 'Extract aggregation helpers when contract tests cover all query patterns.',
    },
}

# Reviewed exceptions for oversized public functions whose signatures/contracts
# make the documented 30-line guidance impractical today.
OVERSIZED_FUNCTION_EXCEPTIONS: dict[str, dict[str, str]] = {
    'composition/reader_factory.py::create': {
        'reason': 'Factory constructor retains full diagnostic signature.',
        'owner': 'composition',
        'removal_condition': 'Split signature into a typed request object.',
    },
    'adapters/waiting_line/waiting_line_settings.py::from_kwargs': {
        'reason': 'Legacy kwargs adapter signature.',
        'owner': 'adapters',
        'removal_condition': 'Collapse to typed settings model.',
    },
    'domain/ports/audit_log.py::append': {
        'reason': 'Append port is the single aggregate audit entry contract.',
        'owner': 'domain',
        'removal_condition': 'Split into focused audit event types.',
    },
    'domain/entities/chunk.py::create': {
        'reason': 'Chunk factory keeps backward-compatible signature.',
        'owner': 'domain',
        'removal_condition': 'Introduce typed chunk construction input.',
    },
    'core/config/models/documents_config.py::validate_per_company_reader_overrides': {
        'reason': 'Pydantic validators require a single method.',
        'owner': 'core config',
        'removal_condition': 'Extract validation helpers behind a thin validator.',
    },
    'domain/ports/tracing_port.py::start_span': {
        'reason': 'Tracing port aggregate signature.',
        'owner': 'domain',
        'removal_condition': 'Split span configuration object.',
    },
    'domain/ports/metering_port.py::record_usage': {
        'reason': 'Metering port aggregate signature.',
        'owner': 'domain',
        'removal_condition': 'Split usage payload object.',
    },
    'adapters/tracing/disabled_tracer.py::start_span': {
        'reason': 'Disabled tracer mirrors port signature exactly.',
        'owner': 'adapters',
        'removal_condition': 'Split span configuration object in port.',
    },
    'domain/value_objects/citation.py::to_dict': {
        'reason': 'Serialization helper for cache; flat dict comprehension over many fields.',
        'owner': 'domain',
        'removal_condition': 'Extract to a shared serialization utility if reused.',
    },
    'composition/container.py::build_session': {
        'reason': 'Composition root builds an async DB session from config.',
        'owner': 'composition',
        'removal_condition': 'Extract session construction into a smaller helper module.',
    },
    'composition/container.py::build_async_engine': {
        'reason': 'Async engine construction helper for composition wiring.',
        'owner': 'composition',
        'removal_condition': 'Extract engine construction into a smaller helper module.',
    },
    'application/ingest_document/metric_normalizer.py::normalize': {
        'reason': 'Orchestrates extraction, validation, and construction of Metric entities.',
        'owner': 'application',
        'removal_condition': 'Split into separate pipeline stages if reused independently.',
    },
    'application/ingest_document/_metric_evidence_extraction.py::extract_evidence_metrics': {
        'reason': 'Single-pass classification of mixed input into entities and candidates.',
        'owner': 'application',
        'removal_condition': 'Extract candidate classification into a separate helper if reused.',
    },
    'application/ingest_document/ingestion_pipeline.py::run_pipeline': {
        'reason': 'Pipeline orchestrator derives a terminal status from per-step outcomes.',
        'owner': 'application',
        'removal_condition': 'Move status policy into a separate helper when seam stabilizes.',
    },
    'adapters/vector_store/neon_pg_vector_write.py::commit_version': {
        'reason': 'Commit version aggregates deactivation, activation and document tracking in one transaction.',
        'owner': 'adapters',
        'removal_condition': 'Extract version flip logic when contract tests cover behavior.',
    },
    'adapters/vector_store/neon_pg_vector_write.py::upsert': {
        'reason': 'Upsert alias handles multiple calling conventions for backward compatibility.',
        'owner': 'adapters',
        'removal_condition': 'Collapse to single calling convention when pipeline is stable.',
    },
    'entrypoints/api/charts.py::get_chart': {
        'reason': 'Chart endpoint aggregates spec validation, KPI fetch, dataset building, and export metadata.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract dataset building and export metadata when Phase Two API stabilizes.',
    },
    'entrypoints/api/charts.py::list_charts': {
        'reason': 'Chart catalogue endpoint aggregates config loading, role filtering, and response building.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract catalogue filtering when Phase Two API stabilizes.',
    },
    'entrypoints/api/kpis.py::list_kpis': {
        'reason': 'KPI list endpoint aggregates permission check, filter building, and response formatting.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract filter building and pagination when Phase Two API stabilizes.',
    },
    'entrypoints/api/dashboard.py::get_dashboard_fingerprints': {
        'reason': 'Fingerprint endpoint computes per-chart hashes via FingerprintService.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract fingerprint computation when chart surface stabilizes.',
    },
    'entrypoints/api/dashboard.py::get_dashboard_layout': {
        'reason': 'Layout GET endpoint handles default/load/filter logic.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract layout loading and permission filtering when layout surface stabilizes.',
    },
    'entrypoints/api/dashboard.py::save_dashboard_layout': {
        'reason': 'Layout PUT endpoint handles optimistic locking, conflict response, and permission filtering.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract conflict handling and permission filtering when layout surface stabilizes.',
    },
    'adapters/repositories/user_repository.py::create_user': {
        'reason': 'Create user handles both memory and Postgres paths with RLS context.',
        'owner': 'adapters',
        'removal_condition': 'Extract Postgres path to separate helper when contract tests stabilize.',
    },
    'entrypoints/api/users.py::list_users': {
        'reason': 'List users endpoint builds response with seat limits and role limits.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract response building helper when Phase Two Point Six API stabilizes.',
    },
    'entrypoints/api/users.py::invite_user': {
        'reason': 'Invite user endpoint validates seat/role limits and creates user.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract limit validation and user creation helpers when Phase Two Point Six API stabilizes.',
    },
    'entrypoints/api/users.py::update_user': {
        'reason': 'Update user endpoint validates role limits and updates user.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract validation and update helpers when Phase Two Point Six API stabilizes.',
    },
    'entrypoints/api/users.py::reset_user_mfa': {
        'reason': 'Reset MFA endpoint validates role eligibility and resets MFA status.',
        'owner': 'entrypoints',
        'removal_condition': 'Extract role validation helper when Phase Two Point Six API stabilizes.',
    },
    'adapters/metering/dynamo_metering_read.py::get_service_breakdown': {
        'reason': 'Service breakdown aggregates costs by service with share calculations.',
        'owner': 'adapters',
        'removal_condition': 'Extract share calculation helper when contract tests cover aggregation.',
    },
    'adapters/metering/dynamo_metering_read.py::get_model_breakdown': {
        'reason': 'Model breakdown aggregates costs by model with token counts and used_for.',
        'owner': 'adapters',
        'removal_condition': 'Extract token aggregation helper when contract tests cover aggregation.',
    },
}
# Private helpers currently above the 60-line ratchet. Entries are removed as
# the ratchet shrinks toward the 30-line target tracked in #185.
OVERSIZED_PRIVATE_FUNCTION_EXCEPTIONS: dict[str, dict[str, str]] = {
    'adapters/audit/postgres_audit_log.py::_append_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/embedding/_embedding_operations.py::_init_embedding': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/embedding/metered_embedding.py::_record_metering': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/llm/_llm_gateway_init.py::_init_llm_gateway': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/llm/_llm_gateway_stream.py::_attempt_step': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/queue/_sqs_queue_init.py::_init_sqs_queue': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/queue/_sqs_queue_misc.py::_normalize_message': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/queue/_sqs_queue_receive.py::_sqs_receive': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/queue/_sqs_queue_send.py::_sqs_send': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/queue/_sqs_queue_start_execution.py::_sqs_start_execution': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_csv_reader_read.py::_read': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ask_question/ask_question.py::_apply_table_highlights': {
        'reason': 'Table citation reminting with async table-port fetch and fail-loudly logging.',
        'owner': 'application',
        'removal_condition': 'Extract shared remint loop when chunk and table paths converge.',
    },
    'adapters/readers/_docx_read.py::_read': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_excel_reader_build_result_from_sheets.py::_build_result_from_sheets': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_excel_reader_extract_openpyxl_sheets.py::_extract_openpyxl_sheets': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_excel_reader_read.py::_read': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_excel_reader_read_xls.py::_read_xls': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_format_reader_selector_init.py::_init__': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_page_router_init.py::_init__': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_page_router_normalize_page_info.py::_normalize_page_info': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_self_hosted_layout_reader_extract_layout.py::_extract_layout': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_table_reader_extract_tables.py::_extract_tables': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_table_reader_read.py::_read': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_table_reader_resolve_underlying.py::_resolve_underlying': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_tesseract_reader_read.py::_read': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_textract_reader_parse_response.py::_parse_response': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/readers/_textract_reader_read.py::_read': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/security/_virus_scanner_helpers.py::_coerce_result': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/security/_virus_scanner_operations.py::_resolve_scan_inputs': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/security/_virus_scanner_scanning.py::_scan_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/storage/_s3_storage_get_object.py::_get_object_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/storage/_s3_storage_init.py::_init_s3_storage': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/storage/_s3_storage_presign.py::_generate_presigned_url': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/tracing/disabled_tracer.py::_start_span_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/tracing/tracing_adapter.py::_start_span_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'adapters',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'adapters/tracing/_tracing_redaction.py::_sanitize_attributes': {
        'reason': 'Redaction helper extended for LLM token and latency metrics.',
        'owner': 'adapters',
        'removal_condition': 'Split redaction helpers once metric allow-list is stable.',
    },
    'adapters/llm/traced_llm.py::_emit_span': {
        'reason': 'Private helper enriches LLM spans with post-call timing and usage data.',
        'owner': 'adapters',
        'removal_condition': 'Split span enrichment helpers once contract tests guard behavior.',
    },
    'adapters/embedding/traced_embedding.py::_emit_span': {
        'reason': 'Private helper enriches embedding spans with post-call timing and usage data.',
        'owner': 'adapters',
        'removal_condition': 'Split span enrichment helpers once contract tests guard behavior.',
    },
    'adapters/rerank/traced_reranker.py::_emit_span': {
        'reason': 'Private helper enriches rerank spans with post-call timing and usage data.',
        'owner': 'adapters',
        'removal_condition': 'Split span enrichment helpers once contract tests guard behavior.',
    },
    'application/ask_question/ask_question.py::_build_citations': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ask_question/ask_question.py::_heavy': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/delete_document/delete_document.py::_cleanup_chunks': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/delete_document/delete_document.py::_run': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/delete_document/delete_document.py::_step_purge': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/delete_document/delete_document.py::_step_purge_expired': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/pipeline_step_worker.py::_execute_request': {
        'reason': 'Pre-existing ingestion dispatch body; renamed only so tracing can wrap it.',
        'owner': 'application',
        'removal_condition': 'Split dispatch into per-step handlers once each branch is tested.',
    },
    'application/ingest_document/pipeline_step_worker.py::_run_step': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/pipeline_step_worker.py::_step_cascade': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/pipeline_step_worker.py::_step_chunk': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/pipeline_step_worker.py::_step_embed': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/pipeline_step_worker.py::_step_save': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/pipeline_step_worker.py::_update_document_stamp': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/scan_worker.py::_enqueue': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/scan_worker.py::_handle_call': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/scan_worker.py::_process_one': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/upload_document.py::_partition_exists': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/ingest_document/upload_document.py::_run': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/onboarding/create_company.py::_run': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/onboarding/create_company.py::_step_execute': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/reprocess/reprocess.py::_enqueue': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/reprocess/reprocess.py::_run': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/source_viewer/_request_to_context.py::_build_source_viewer_context': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/source_viewer/_request_to_context.py::_split_inputs': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/update_document/update_document.py::_enqueue': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/update_document/update_document.py::_flag_affected': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/update_document/update_document.py::_partition_exists': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/update_document/update_document.py::_run': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'application/update_document/update_document.py::_update_stamp': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'application',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/_adapter_stacks_extraction.py::_build_extraction_stack': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_bind_reader_factory_builders': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_container_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_onboarding_use_case_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_page_router_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_reprocess_use_case_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_scan_worker_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_step_functions_worker_set_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_tracing_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_upload_use_case_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_build_waiting_line_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/reader_registry.py::_build_reader_registry_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'composition',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'core/config/loader.py::_load_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'core',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'core/config/models/config.py::_validate_model_rules': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'core',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'core/security/_citation_locator_codec.py::_normalize_claims': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'core',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'core/security/_citation_locator_issue.py::_mint_citation_locator_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'core',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'core/security/_citation_locator_verify.py::_verify_citation_locator': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'core',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'domain/entities/_document_version_init.py::_init_document_version': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'domain',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'domain/services/_calculator_calculate.py::_calculate_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'domain',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'domain/services/_calculator_operations.py::_collect_inputs': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'domain',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'domain/services/_evidence_checker_operations.py::_check_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'domain',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'domain/services/_output_gate_operations.py::_check_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'domain',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'domain/services/model_router.py::_route_impl': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'domain',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/_current_user_1.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/_shared.py::_build_frozen_request_context': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/_shared.py::_events_from_outcome': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/ask.py::_generator': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/ask.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/documents.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/documents.py::_run_use_case': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/feedback.py::_find_repository_candidates': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/feedback.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/feedback.py::_merge_stored': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/feedback.py::_repository_list': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/feedback.py::_repository_store': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/source_viewer.py::_extract_context_and_data': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/source_viewer.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/source_viewer.py::_invoke_source_viewer': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/source_viewer.py::_resolve_use_case': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/threads.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/threads.py::_item_to_dict': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/threads.py::_repository_get': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/threads.py::_repository_list': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/threads.py::_resolve_context_and_data_threads': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/upload.py::_handle': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/upload.py::_partition_exists': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'entrypoints/api/upload.py::_validate_form': {
        'reason': 'Private helper exceeds the 60-line ratchet; pending refactor.',
        'owner': 'entrypoints',
        'removal_condition': 'Split the helper once a focused seam is extracted.',
    },
    'composition/container.py::_database_url_from_config': {
        'reason': 'Private helper builds a DB URL and pool settings from config.',
        'owner': 'composition',
        'removal_condition': 'Extract into a typed settings object.',
    },
}

# ============================================================
# Test: Only core/config reads env vars
# ============================================================


@pytest.mark.architecture
class TestNoEnvVarsOutsideConfig:
    """Ensure only core/config reads environment variables."""

    @pytest.mark.parametrize('module', NO_ENV_MODULES)
    def test_no_os_getenv(self, module: str) -> None:
        """No os.getenv calls outside core/config."""
        for filepath in get_python_files(SRC_ROOT / module):
            tree = parse_python_file(filepath)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == 'os'
                    and node.func.attr == 'getenv'
                ):
                    pytest.fail(
                        f'{filepath}:{node.lineno}: '
                        f'Direct os.getenv() call found. '
                        f'Use core.config.get_config() instead.'
                    )

    @pytest.mark.parametrize('module', NO_ENV_MODULES)
    def test_no_os_environ(self, module: str) -> None:
        """No os.environ access outside core/config."""
        for filepath in get_python_files(SRC_ROOT / module):
            tree = parse_python_file(filepath)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == 'os'
                    and node.attr == 'environ'
                ):
                    pytest.fail(
                        f'{filepath}:{node.lineno}: '
                        f'Direct os.environ access found. '
                        f'Use core.config.get_config() instead.'
                    )


# ============================================================
# Test: No vendor imports in domain/application
# ============================================================


@pytest.mark.architecture
class TestNoVendorImportsInBusinessCode:
    """Ensure domain and application don't import vendor libraries."""

    @pytest.mark.parametrize('module', ['domain', 'application'])
    def test_no_forbidden_imports(self, module: str) -> None:
        """No forbidden vendor imports in domain/application."""
        for filepath in get_python_files(SRC_ROOT / module):
            tree = parse_python_file(filepath)
            imports = get_all_imports(tree)
            forbidden_found = imports & FORBIDDEN_VENDORS
            assert not forbidden_found, (
                f'{filepath}: Forbidden vendor imports found: {forbidden_found}. '
                f'Move vendor code to adapters/.'
            )

    @pytest.mark.parametrize('module', ['domain', 'application'])
    def test_no_vendor_branching(self, module: str) -> None:
        """No vendor-name string comparisons in business logic."""
        for filepath in get_python_files(SRC_ROOT / module):
            tree = parse_python_file(filepath)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Compare):
                    continue
                compared = [node.left, *node.comparators]
                literals = [
                    item.value.lower()
                    for item in compared
                    if isinstance(item, ast.Constant) and isinstance(item.value, str)
                ]
                for literal in literals:
                    for pattern in VENDOR_BRANCHING_PATTERNS:
                        if pattern in literal:
                            pytest.fail(
                                f'{filepath}:{node.lineno}: Vendor name {pattern!r} is '
                                f'compared in business code. Choose behaviour via a port.'
                            )


# ============================================================
# Test: Every repo/search/cache method takes company_id
# ============================================================


@pytest.mark.architecture
class TestCompanyIdOnAllQueries:
    """Ensure all repository, search, and cache methods require company_id."""

    def _find_methods_without_company_id(self, package: str) -> list[tuple[str, str, int]]:
        """Find methods that don't have company_id parameter."""
        return find_methods_without_company_id(SRC_ROOT / package)

    def test_repositories_require_company_id(self) -> None:
        """All repository methods must take company_id."""
        violations = self._find_methods_without_company_id('adapters/repositories')
        assert not violations, 'Repository methods missing company_id parameter:\n' + '\n'.join(
            f'  {f}:{line} {m}' for f, m, line in violations
        )

    def test_vector_store_requires_company_id(self) -> None:
        """All vector store methods must take company_id."""
        violations = self._find_methods_without_company_id('adapters/vector_store')
        assert not violations, 'Vector store methods missing company_id parameter:\n' + '\n'.join(
            f'  {f}:{line} {m}' for f, m, line in violations
        )

    def test_cache_requires_company_id(self) -> None:
        """All cache methods must take company_id."""
        violations = self._find_methods_without_company_id('adapters/cache')
        assert not violations, 'Cache methods missing company_id parameter:\n' + '\n'.join(
            f'  {f}:{line} {m}' for f, m, line in violations
        )


# ============================================================
# Test: Money uses Decimal, never float
# ============================================================


@pytest.mark.architecture
class TestMoneyUsesDecimal:
    """Ensure Money value object uses Decimal, not float."""

    def test_money_amount_is_decimal(self) -> None:
        """Money.amount must be annotated as Decimal."""
        money_files = list((SRC_ROOT / 'domain' / 'value_objects').glob('*money*.py'))
        if not money_files:
            pytest.skip('Money value object not yet implemented')

        for filepath in money_files:
            tree = parse_python_file(filepath)
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and 'money' in node.name.lower():
                    for item in node.body:
                        if (
                            isinstance(item, ast.AnnAssign)
                            and isinstance(item.target, ast.Name)
                            and item.target.id == 'amount'
                        ):
                            # Check annotation
                            if isinstance(item.annotation, ast.Name):
                                assert item.annotation.id == 'Decimal', (
                                    f'{filepath}:{item.lineno}: Money.amount must be Decimal, '
                                    f'got {item.annotation.id}'
                                )
                            elif isinstance(item.annotation, ast.Subscript):
                                assert isinstance(item.annotation.value, ast.Name), (
                                    f'{filepath}:{item.lineno}: Money.amount annotation unclear'
                                )
                                assert item.annotation.value.id == 'Decimal', (
                                    f'{filepath}:{item.lineno}: Money.amount must be Decimal'
                                )

    def test_no_float_in_value_objects(self) -> None:
        """No float type annotations in value_objects package (except Confidence and percentages)."""
        allowed_float_files = {'confidence.py', 'cost_summary.py'}
        for filepath in get_python_files(SRC_ROOT / 'domain/value_objects'):
            if filepath.name in allowed_float_files:
                continue
            tree = parse_python_file(filepath)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.AnnAssign)
                    and isinstance(node.annotation, ast.Name)
                    and node.annotation.id == 'float'
                ):
                    pytest.fail(
                        f'{filepath}:{node.lineno}: float annotation found in value_objects. '
                        f'Use Decimal for monetary values.'
                    )


# ============================================================
# Test: No hidden dependency construction
# ============================================================


@pytest.mark.architecture
class TestNoHiddenDependencyConstruction:
    """Ensure adapters/composition are the only places constructing external clients."""

    @pytest.mark.parametrize('module', ['domain', 'application', 'entrypoints'])
    def test_no_direct_client_construction(self, module: str) -> None:
        """No direct boto3/httpx/litellm client construction in business code."""
        violations = find_forbidden_constructor_calls(SRC_ROOT / module)
        assert not violations, 'Direct external client construction found:\n' + '\n'.join(
            f'  {filepath}:{lineno} {name}' for filepath, name, lineno in violations
        )


# ============================================================
# Test: One main class per file, file matches class name
# ============================================================


@pytest.mark.architecture
class TestFileClassNaming:
    """Ensure one main class per file, filename matches class name."""

    def test_file_class_naming(self) -> None:
        """Each .py file should have a main class matching the filename."""
        # Files allowed to have multiple classes
        allowed_multi_class = {
            'models.py',  # Config models
            'errors.py',  # Error classes
            'types.py',  # Type definitions
            'charts_response.py',  # Chart response models (Phase 2)
            'dashboard_response.py',  # Dashboard response models (Phase 2)
            'kpis_response.py',  # KPI response models (Phase 2)
            'mfa_reset_response.py',  # MFA reset response model (Phase 2.6)
            'notifications_response.py',  # Notifications response models (Phase 2.6)
            'source_viewer_response.py',  # Source viewer response models (Phase 2)
            'user_list_response.py',  # User list response models (Phase 2.6)
            'user_request.py',  # User request models (Phase 2.6)
            'user_response.py',  # User response model (Phase 2.6)
            'user.py',  # User entity with MfaStatus and UserStatus enums (Phase 2.6)
            'action_permission.py',  # Action permission and authenticated principal
            'notification_preferences_port.py',  # Notification preferences port classes
            'cost.py',  # Cost API response models (Phase 2.6)
            'cost_responses.py',  # Cost API response models (Phase 2.6)
            'cost_summary.py',  # Cost summary value objects (Phase 2.6)
        }

        # Files where class name doesn't match filename (legacy/existing)
        allowed_name_mismatch = {
            'loader.py': 'ConfigLoader',
            # Issue #371 fixes this port's module path while naming the class
            # DashboardLayoutRepositoryPort.
            'dashboard_layout_repository.py': 'DashboardLayoutRepositoryPort',
            # Issue #377 explicitly places KpiRebuildJob in kpi_rebuild.py.
            'kpi_rebuild.py': 'KpiRebuildJob',
            # Issue #378 explicitly places FingerprintService in fingerprint.py,
            # which conflicts with CODING_STANDARDS.md §3 file/class naming. The
            # ticket path wins (as for #377); the choice is recorded in the
            # service module docstring. Do not add further exemptions casually.
            'fingerprint.py': 'FingerprintService',
        }

        for filepath in SRC_ROOT.rglob('*.py'):
            # Skip __init__.py, test files, and config files
            if filepath.name in {'__init__.py', 'conftest.py'}:
                continue
            if 'test' in filepath.parts:
                continue

            tree = parse_python_file(filepath)
            classes = find_class_defs(tree)

            # Filter out private classes, exceptions, and base classes
            public_classes = [
                (name, start, end)
                for name, start, end in classes
                if not name.startswith('_')
                and not name.endswith('Error')
                and not name.endswith('Exception')
                and name not in {'Config', 'Settings', 'BaseModel', 'Protocol'}
            ]

            if not public_classes:
                continue  # No public classes - might be a module with only functions

            # Allow multiple classes in certain files
            if filepath.name in allowed_multi_class:
                continue

            # Allow name mismatch for certain files
            if filepath.name in allowed_name_mismatch:
                expected_class = allowed_name_mismatch[filepath.name]
                if len(public_classes) == 1 and public_classes[0][0] == expected_class:
                    continue

            if len(public_classes) > 1:
                pytest.fail(
                    f'{filepath}: Multiple public classes found: '
                    f'{[c[0] for c in public_classes]}. '
                    f'One main class per file.'
                )

            class_name = public_classes[0][0]
            expected_filename = self._to_snake_case(class_name) + '.py'
            if filepath.name != expected_filename:
                pytest.fail(
                    f'{filepath}: Filename should be {expected_filename} '
                    f'to match class {class_name}'
                )

    def _to_snake_case(self, name: str) -> str:
        """Convert PascalCase to snake_case."""
        s1 = re.sub(r'(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', s1).lower()


# ============================================================
# Test: Every folder has a README.md
# ============================================================


@pytest.mark.architecture
class TestFolderReadmes:
    """Ensure every package folder has a README.md."""

    def test_all_folders_have_readme(self) -> None:
        """Every package folder, including src/finsight itself, has README.md."""
        missing = find_folders_missing_readme(SRC_ROOT)
        assert not missing, 'Missing README.md in folders:\n' + '\n'.join(
            f'  src/finsight/{m}' for m in missing
        )


# ============================================================
# Test: File and function size limits
# ============================================================


@pytest.mark.architecture
class TestSizeLimits:
    """Files under 300 lines and public functions under 30 lines."""

    def test_file_line_count(self) -> None:
        """Files should be under ~300 lines unless a reviewed exception applies."""
        oversized = []
        for filepath in SRC_ROOT.rglob('*.py'):
            if '__pycache__' in filepath.parts:
                continue
            lines = filepath.read_text().count('\n')
            if lines <= MAX_FILE_LINES:
                continue
            relative = str(filepath.relative_to(SRC_ROOT))
            exception = OVERSIZED_FILE_EXCEPTIONS.get(relative)
            if exception is None:
                oversized.append(f'{relative}: {lines} lines')
                continue
            for required in ('reason', 'owner', 'removal_condition'):
                if not exception.get(required):
                    oversized.append(f'{relative}: missing exception field {required}')

        assert not oversized, 'Oversized files without a valid exception:\n' + '\n'.join(
            f'  {item}' for item in oversized
        )

    def test_function_line_count(self) -> None:
        """Public functions should be under ~30 lines."""
        oversized = []
        for filepath in SRC_ROOT.rglob('*.py'):
            if '__pycache__' in filepath.parts:
                continue
            relative = str(filepath.relative_to(SRC_ROOT))
            tree = parse_python_file(filepath)
            for name, start, end in find_function_defs(tree):
                if name.startswith('_'):
                    continue
                lines = end - start + 1
                if lines <= MAX_FUNCTION_LINES:
                    continue
                key = f'{relative}::{name}'
                oversized.append(f'{key}: {lines} lines')

        # Function exceptions, kept separate so a new oversized function fails.
        for key in list(oversized):
            exception_name = key.split(': ', 1)[0]
            if exception_name in OVERSIZED_FUNCTION_EXCEPTIONS and all(
                OVERSIZED_FUNCTION_EXCEPTIONS[exception_name].get(field)
                for field in ('reason', 'owner', 'removal_condition')
            ):
                oversized.remove(key)

        assert not oversized, 'Oversized functions:\n' + '\n'.join(
            f'  {item}' for item in oversized
        )

    def test_private_function_line_count(self) -> None:
        """Private helpers should be under ~60 lines."""
        oversized = []
        for filepath in SRC_ROOT.rglob('*.py'):
            if '__pycache__' in filepath.parts:
                continue
            relative = str(filepath.relative_to(SRC_ROOT))
            tree = parse_python_file(filepath)
            for name, start, end in find_function_defs(tree):
                if not (name.startswith('_') and not name.startswith('__')):
                    continue
                lines = end - start + 1
                if lines <= MAX_PRIVATE_FUNCTION_LINES:
                    continue
                key = f'{relative}::{name}'
                oversized.append(f'{key}: {lines} lines')

        # Private function exceptions, kept separate so a new oversized helper fails.
        for key in list(oversized):
            exception_name = key.split(': ', 1)[0]
            if exception_name in OVERSIZED_PRIVATE_FUNCTION_EXCEPTIONS and all(
                OVERSIZED_PRIVATE_FUNCTION_EXCEPTIONS[exception_name].get(field)
                for field in ('reason', 'owner', 'removal_condition')
            ):
                oversized.remove(key)

        assert not oversized, 'Oversized private functions:\n' + '\n'.join(
            f'  {item}' for item in oversized
        )


# ============================================================
# Test: No 'if env == "prod"' in business code
# ============================================================


@pytest.mark.architecture
class TestNoEnvironmentChecksInBusinessCode:
    """Ensure no environment-specific logic in domain/application/adapters."""

    @pytest.mark.parametrize('module', ['domain', 'application', 'adapters', 'entrypoints'])
    def test_no_prod_checks(self, module: str) -> None:
        """No Environment.PRODUCTION or 'production' string checks in business code."""
        for filepath in get_python_files(SRC_ROOT / module):
            tree = parse_python_file(filepath)

            # Check for direct 'production' comparisons.
            for node in ast.walk(tree):
                if not isinstance(node, ast.Compare):
                    continue
                compared = [node.left, *node.comparators]
                literals = [
                    item.value.lower()
                    for item in compared
                    if isinstance(item, ast.Constant) and isinstance(item.value, str)
                ]
                if any('production' in literal for literal in literals):
                    pytest.fail(
                        f'{filepath}:{node.lineno}: '
                        f'Direct production/string environment check found. '
                        f'Use config switches instead.'
                    )

            # Check for Environment.PRODUCTION enum usage.
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and (
                    isinstance(node.value, ast.Name)
                    and node.value.id == 'Environment'
                    and node.attr == 'PRODUCTION'
                ):
                    pytest.fail(
                        f'{filepath}:{node.lineno}: '
                        f'Direct Environment.PRODUCTION check found. '
                        f'Use config switches instead.'
                    )


# ============================================================
# Test: Step module <-> test file pairing (source viewer)
# ============================================================


@pytest.mark.architecture
class TestStepModuleHasTestFile:
    """Each public step module must have a matching test file.

    A 1:1 correspondence is enforced between modules in
    ``src/finsight/application/source_viewer/steps/`` and test files in
    ``tests/unit/application/source_viewer/steps/`` so that no step class ships
    without coverage (regression guard for #205-#210).
    """

    def test_step_module_has_test_file(self) -> None:
        """Every public step module has a matching ``test_<module>.py``."""
        steps_src = SRC_ROOT / 'application' / 'source_viewer' / 'steps'
        steps_tests = _REPO_ROOT / 'tests' / 'unit' / 'application' / 'source_viewer' / 'steps'

        unpaired_modules: list[str] = []
        for module_path in sorted(steps_src.glob('*.py')):
            if module_path.name == '__init__.py':
                continue
            if module_path.name.startswith('_'):
                continue
            expected_test = steps_tests / f'test_{module_path.stem}.py'
            if not expected_test.exists():
                unpaired_modules.append(
                    f'{module_path.relative_to(_REPO_ROOT)} '
                    f'-> {expected_test.relative_to(_REPO_ROOT)}'
                )

        assert not unpaired_modules, (
            'Step modules missing a test file (expected tests/unit/.../test_<module>.py):\n'
            + '\n'.join(f'  {item}' for item in unpaired_modules)
        )


@pytest.mark.architecture
class TestStepRunDocstrings:
    """Every public ``run`` method on a step class has a docstring."""

    def test_public_run_methods_have_docstrings(self) -> None:
        violations: list[str] = []
        for filepath in SRC_ROOT.rglob('*.py'):
            if '__pycache__' in filepath.parts:
                continue
            relative = str(filepath.relative_to(SRC_ROOT))
            tree = parse_python_file(filepath)
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                if not node.name.endswith('Step'):
                    continue
                for item in node.body:
                    if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    if item.name != 'run':
                        continue
                    if ast.get_docstring(item) is not None:
                        continue
                    violations.append(f'{relative}::{node.name}.run')

        assert not violations, 'Step run methods missing docstrings:\n' + '\n'.join(
            f'  {item}' for item in violations
        )


_REPO_ROOT = Path(__file__).parent.parent.parent
_INVARIANTS_REL = 'tests/architecture/test_invariants.py'
_TEST_INVARIANTS_ABS = Path(__file__).resolve()

# Pre-existing commits in which an excepted file's latest commit also touches
# test_invariants.py. These predate the freshness gate and are grandfathered.
_LEGACY_EXCEPTION_FRESHNESS_COMMITS = frozenset(
    {
        '49f5f0a7255c170e91e7b8e8bb245f8dd331d217',  # pragma: allowlist secret
        '4a430485dac2938b45ca1a7a545134b6de19e204',  # pragma: allowlist secret
        '58525734af5d9f76e9c9598e036bd253a3e74aa8',  # pragma: allowlist secret
        '95fbac019349f7d2777d2bbbf60e9df5ad10074d',  # pragma: allowlist secret
        '9dd468902e773f346cec05073037a75af477dc3d',  # pragma: allowlist secret
        '60a19630b3feb8516e548a907f7be8a68f7abf29',  # pragma: allowlist secret
        'f9f049739717f6e5d5914f4cc60e936cdc2b410e',  # pragma: allowlist secret
        # Phase 1 commits below predate the first CI run of the branch (the
        # gate is CI-only via CHECK_EXCEPTION_FRESHNESS) and touched an
        # excepted file together with this list, same class as the entries
        # above. Refs #290.
        'c71bdd86f0f66a0094f7e01e6f91874d0cceaf9c',  # pragma: allowlist secret — feat(obs): add llm_content_capture switch (#274)
        '4d6d279f149aa5d30da0a296d135a6f8221186ce',  # pragma: allowlist secret — feat(ingest): run ingestion end-to-end (#239)
        # Group 2 ordered-blocks: chore(web) commit touched test_invariants.py for
        # folder README test, not for adding exception entries.
        'd4dec88b706bb377052ca1720a62abd5cd04bae6',  # pragma: allowlist secret — chore(web): regenerate OpenAPI types
        # Stage C commits that introduced oversized file exceptions alongside
        # the excepted files. Refs #310.
        '9c2771edab54eed7ec586102f037fd81d9da96df',  # pragma: allowlist secret — feat(vector-store): add vector_store switch with Neon adapter
        # Merge commits from updating PR branches with main (which includes the
        # legacy exception fix). These also touch test_invariants.py. Refs #310.
        'fe1a4109a70450e8bd723364b9959b1f6c269c80',  # pragma: allowlist secret — Merge main into pr/c1-vector-store
        'dcddf48dc1b4a75c5727cbcd3c555b86a49fdf22',  # pragma: allowlist secret — Merge pr/c1-vector-store: docs(adapters) (#316)
        # Phase 2 commit that touched documents.py and test_invariants.py together.
        '8fc882cef985c41a413349676b0b7a86336be4a0',  # pragma: allowlist secret — feat: Phase 2.6: Users Management API (Phase 2.6 Settings)
        # feat(observability): trace every ingestion pipeline step (#499)
        '547c23db26a791ea7dce16cf2c72274907334153',  # pragma: allowlist secret
        # feat(observability): implement ingestion observability, fix alarms, deploy ingestion compute, SigV4 OTLP, X-Ray, content capture (#503)
        '2e8f8a6e983d9aebad6c96e55e677e7a3464ffbd',  # pragma: allowlist secret
        # fix(queue): add logging to health_check for debugging queue unreachable errors (#520)
        '607e16efaf2eebbb4ec0b8350daf71d7aacf0537',  # pragma: allowlist secret
        # Pre-merge commit on fix/queue-health-check-logging branch (same change as #520).
        'd1339270ed2ded860039e718ac910e0db6ba5073',  # pragma: allowlist secret
        # feat(#563): Mount source viewer API routes with proper auth and migrate frontend to generated client
        'e282cbc4e36147ff3fa2391c20924eca744bf107',  # pragma: allowlist secret
        # feat(#562): normalize reader output to Metric entities for KPI materialization
        '8c153ddf905100075b14fac3eba3c9289cdb86ec',  # pragma: allowlist secret
        # fix(source-viewer): resolve CI failures - pydantic validation, 403/404, exception freshness
        '7223be038f107cdd51fd91e5faf002296aa8a541',  # pragma: allowlist secret
        # Merge commit for PR #564 (Phase 2 structured answers + KPI ingestion + source viewer API + table backfill)
        '5127ef04a273d580955332329ceba91a7395e47e',  # pragma: allowlist secret
        # Squashed Group 2 merge (PR #609): touched test_invariants.py for the
        # grandfathered exception entries while also being the latest commit on
        # the excepted source files.
        '28fdb4b714dc85e205a15a9b4841ef871ac181cb',  # pragma: allowlist secret
        # fix(ask): mint table row/cell highlight locators (#620) — exception
        # entries added for chunk_highlight_service.py and ask_question.py in
        # same commit as source changes; grandfathered.
        '9e537a4059ef6c300e6fa3f3b388689798c3638d',  # pragma: allowlist secret
        # Merge main into fix/614-ask-citation-highlight — also touches
        # test_invariants.py for exception entries while being latest on
        # excepted source files; grandfathered.
        '7a53299b128b7b8983ed257ae52cd4a1269a9092',  # pragma: allowlist secret
    }
)


_EXCEPTION_ENTRY = re.compile(
    r"^\s+'([^']+)': \{\s*\n(.*?)^\s+\},",
    re.MULTILINE | re.DOTALL,
)
_REMOVAL_CONDITION = re.compile(r"'removal_condition':\s*'([^']*)'")
_EXCEPTION_SECTIONS = (
    ('OVERSIZED_FILE_EXCEPTIONS', 'OVERSIZED_FUNCTION_EXCEPTIONS'),
    ('OVERSIZED_FUNCTION_EXCEPTIONS', 'OVERSIZED_PRIVATE_FUNCTION_EXCEPTIONS'),
    ('OVERSIZED_PRIVATE_FUNCTION_EXCEPTIONS', '\n\n\n#'),
)


def _parse_exception_items(text: str) -> list[tuple[str, str]]:
    """Return (relative_path, removal_condition) for each exception entry."""
    items: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for start_marker, end_marker in _EXCEPTION_SECTIONS:
        start = text.find(start_marker)
        if start == -1:
            continue
        end = text.find(end_marker, start)
        section = text[start:] if end == -1 else text[start:end]
        for match in _EXCEPTION_ENTRY.finditer(section):
            relative = match.group(1).split('::', 1)[0]
            removal = _REMOVAL_CONDITION.search(match.group(2))
            item = (relative, removal.group(1) if removal else '')
            if item not in seen:
                seen.add(item)
                items.append(item)
    return items


def _git(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ['git', *args],  # noqa: S607
        cwd=cwd or _REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _latest_commit_touching(repo_rel_file: str) -> str | None:
    result = _git('log', '-1', '--format=%H', '--', repo_rel_file)
    sha = result.stdout.strip()
    return sha or None


def _commit_files(sha: str) -> set[str]:
    result = _git('diff-tree', '--root', '-m', '--no-commit-id', '--name-only', '-r', sha)
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def _working_tree_changed_files() -> set[str]:
    changed: set[str] = set()
    for args in (['diff', '--name-only', 'HEAD'], ['diff', '--cached', '--name-only']):
        result = _git(*args)
        changed.update(line.strip() for line in result.stdout.splitlines() if line.strip())

    status = _git('status', '--porcelain')
    for raw_line in status.stdout.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            continue
        # Handle renames: "R  old -> new"
        path_part = line.strip().split(maxsplit=1)[-1]
        if ' -> ' in path_part:
            path_part = path_part.split(' -> ', 1)[-1]
        changed.add(path_part.strip())
    return changed


def _current_ticket_number(repo_root: Path) -> str | None:
    for env_name in ('CHECK_EXCEPTION_FRESHNESS_PR', 'GITHUB_PR_NUMBER', 'PR_NUMBER'):
        value = os.getenv(env_name)
        if value and value.isdigit():
            return value

    ref = os.getenv('GITHUB_REF', '')
    match = re.search(r'refs/pull/(\d+)/', ref)
    if match:
        return match.group(1)

    for env_name in ('GITHUB_HEAD_REF', 'GITHUB_REF_NAME'):
        value = os.getenv(env_name)
        if value:
            match = re.search(r'(\d+)', value)
            if match:
                return match.group(1)

    try:
        message = _git('log', '-1', '--format=%s', cwd=repo_root).stdout
    except (OSError, ValueError, UnicodeError):
        message = ''
    match = re.search(r'#(\d+)', message)
    if match:
        return match.group(1)

    try:
        branch = _git('branch', '--show-current', cwd=repo_root).stdout.strip()
    except (OSError, ValueError, UnicodeError):
        branch = ''
    match = re.search(r'(\d+)', branch)
    if match and branch:
        return match.group(1)
    return None


def _references_ticket(removal_condition: str, number: str) -> bool:
    return bool(re.search(rf'(?<!\d){re.escape(number)}(?!\d)', removal_condition))


@pytest.mark.architecture
class TestExceptionFreshness:
    """Gate preventing oversized-file/function exceptions from being refreshed.

    Runs only when ``CHECK_EXCEPTION_FRESHNESS=1`` (set in CI).
    """

    def test_exception_entries_are_not_freshly_added(self) -> None:
        """Exception entries may not be introduced alongside their file."""
        if os.getenv('CHECK_EXCEPTION_FRESHNESS') != '1':
            pytest.skip('Set CHECK_EXCEPTION_FRESHNESS=1 to enable this check.')

        disk_text = _TEST_INVARIANTS_ABS.read_text()
        disk_items = _parse_exception_items(disk_text)

        inv_rel = _INVARIANTS_REL
        try:
            head_text = _git('show', f'HEAD:{inv_rel}').stdout
        except (OSError, ValueError, UnicodeError):
            head_text = ''
        head_keys = (
            {relative for relative, _ in _parse_exception_items(head_text)} if head_text else set()
        )

        changed_files = _working_tree_changed_files()
        current_number = _current_ticket_number(_REPO_ROOT)

        violations: list[str] = []
        checked_files: set[str] = set()
        for relative, removal_condition in disk_items:
            repo_file = 'src/finsight/' + relative

            # Condition 1: latest commit touching the excepted file must not
            # also touch the exception list, unless grandfathered.
            if relative not in checked_files:
                checked_files.add(relative)
                sha = _latest_commit_touching(repo_file)
                if (
                    sha is not None
                    and inv_rel in _commit_files(sha)
                    and sha not in _LEGACY_EXCEPTION_FRESHNESS_COMMITS
                ):
                    violations.append(
                        f'{relative}: latest commit touching {repo_file} '
                        f'({sha[:8]}) also touches {inv_rel}.'
                    )

            # Condition 2: removal_condition must not cite the current ticket/PR.
            if current_number is not None and _references_ticket(removal_condition, current_number):
                violations.append(
                    f'{relative}: removal_condition references current ticket/PR #{current_number}.'
                )

            # Condition 3/4: a newly added exception entry may not land together
            # with changes to the file it excuses.
            newly_added = relative not in head_keys if head_text else False
            if newly_added and repo_file in changed_files:
                violations.append(
                    f'{relative}: newly added exception for {repo_file} lands in the '
                    f'same change as modifications to that file.'
                )

        assert not violations, 'Oversized exception freshness violations:\n' + '\n'.join(
            f'  {v}' for v in violations
        )
