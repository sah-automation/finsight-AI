from typing import Literal

from .strict_base_model import (
    StrictBaseModel,
)


class SwitchesConfig(StrictBaseModel):
    # Phase 1 active switches
    parallel_steps: bool = True
    backup_request_enabled: bool = True
    prompt_cache_enabled: bool = True
    answer_cache_enabled: bool = True
    # Vector store switch: neon_pgvector (pilot) or aurora_pgvector (standard)
    vector_store: Literal['neon_pgvector', 'aurora_pgvector'] = 'neon_pgvector'
    # Secrets provider switch: parameter_store (pilot) or secrets_manager (standard)
    secrets_provider: Literal['parameter_store', 'secrets_manager'] = 'parameter_store'
    # Observability backend switch: cloudwatch (pilot) or otlp_endpoint (standard)
    observability_backend: Literal['cloudwatch', 'otlp_endpoint'] = 'cloudwatch'
    # LLM transport switch: remote_gateway (pilot, issue #330) or in_process (standard)
    llm_transport: Literal['remote_gateway', 'in_process'] = 'in_process'
    # Identity directory: development fake (local) or Cognito admin API (deployed)
    identity_directory: Literal['development', 'cognito'] = 'development'
    # Token verification: none (dev/test) or cognito_jwt (production/staging)
    token_verification: Literal['none', 'cognito_jwt'] = 'none'
    # Source-viewer block order: legacy_flattened (safe default) or ordered_blocks_v1
    # (requires the ordered-blocks reprocess job marked complete). Owner: Sonu Gupta.
    ordered_blocks: Literal['legacy_flattened', 'ordered_blocks_v1'] = 'legacy_flattened'
    # Source-viewer chunk highlight: off (no highlight) or on (precise answer-derived
    # spans on either ordered_blocks path). Owner: Sonu Gupta. Rollback: off + deploy.
    chunk_highlight: Literal['off', 'on'] = 'off'
    # Legacy switches for compatibility
    reranker_enabled: bool = True
    async_textract_enabled: bool = True
    ocr_fallback_enabled: bool = True
    role_cache_enabled: bool = True
    detailed_tracing_enabled: bool = True
    waiting_line_enabled: bool = True
    usage_metering_enabled: bool = True
    per_sentence_citation_check: bool = True
    parallel_retrieval_enabled: bool = True
    llm_content_capture_enabled: bool = True
