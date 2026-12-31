from collections.abc import Mapping

from pydantic import model_validator

from .access_config import AccessConfig
from .answer_check_config import AnswerCheckConfig
from .app_config import AppConfig
from .audit_log_config import AuditLogConfig
from .auth_config import AuthConfig
from .cache_config import CacheConfig
from .caches_config import CachesConfig
from .chart_spec import ChartSpec  # noqa: TC001
from .charts_config import ChartsConfig
from .consistency_config import ConsistencyConfig
from .dashboard_config import DashboardConfig
from .database_config import DatabaseConfig
from .documents_config import DocumentsConfig
from .edge_config import EdgeConfig
from .encryption_config import EncryptionConfig
from .environment import Environment
from .golden_set_config import GoldenSetConfig
from .ingestion_config import IngestionConfig
from .kpi_config import KPI_CODES, KpiConfig
from .kpi_tolerance import (
    ToleranceAbsolute,
    TolerancePercentOfExpectedPlusAbsoluteFloor,
)
from .lambda_config import LambdaConfig
from .llm_config import LlmConfig
from .metering_config import MeteringConfig
from .metric_normalization_config import MetricNormalizationConfig
from .models_config import ModelsConfig
from .notifications_config import NotificationsConfig
from .observability_config import ObservabilityConfig
from .output_gate_config import OutputGateConfig
from .permissions_config import PermissionsConfig
from .profile_config import ProfileConfig
from .protection_config import ProtectionConfig
from .question_flow_config import QuestionFlowConfig
from .queue_config import QueueConfig
from .readers_config import ReadersConfig
from .reranker_config import RerankerConfig
from .retrieval_config import RetrievalConfig
from .runtime_model_identity_deriver import derive_runtime_model_identity
from .scale_config import ScaleConfig
from .security_config import SecurityConfig
from .source_viewer_context_window_config import SourceViewerContextWindowConfig
from .storage_config import StorageConfig
from .strict_base_model import (
    _MIN_PRODUCTION_TRACE_SAMPLE_RATE,
    StrictBaseModel,
)
from .switches_config import SwitchesConfig
from .table_review_config import TableReviewConfig
from .traffic_config import TrafficConfig
from .vector_store_config import VectorStoreConfig
from .web_config import WebConfig
from .word_heading_rule_config import WordHeadingRuleConfig


class Config(StrictBaseModel):
    app: AppConfig
    switches: SwitchesConfig
    llm: LlmConfig
    vector_store: VectorStoreConfig
    readers: ReadersConfig
    reranker: RerankerConfig
    caches: CachesConfig
    queue: QueueConfig
    storage: StorageConfig
    auth: AuthConfig
    metering: MeteringConfig
    observability: ObservabilityConfig
    security: SecurityConfig
    ingestion: IngestionConfig | None = None
    metric_normalization: MetricNormalizationConfig | None = None
    documents: DocumentsConfig | None = None
    retrieval: RetrievalConfig | None = None
    question_flow: QuestionFlowConfig | None = None
    output_gate: OutputGateConfig | None = None
    consistency: ConsistencyConfig | None = None
    answer_check: AnswerCheckConfig | None = None
    access: AccessConfig | None = None
    permissions: PermissionsConfig | None = None
    # Extended Phase 1 typed sections
    database: DatabaseConfig | None = None
    traffic: TrafficConfig | None = None
    protection: ProtectionConfig | None = None
    encryption: EncryptionConfig | None = None
    lambda_: LambdaConfig | None = None
    models: ModelsConfig | None = None
    cache: CacheConfig | None = None
    edge: EdgeConfig | None = None
    scale: ScaleConfig | None = None
    kpi: KpiConfig | None = None
    # Phase 2 typed sections
    charts: ChartsConfig | None = None
    dashboard: DashboardConfig | None = None
    web: WebConfig | None = None
    # Phase 2 - Notifications Configuration
    notifications: NotificationsConfig | None = None
    golden_set: GoldenSetConfig | None = None
    # Phase 2 - Audit Log Configuration
    audit_log: AuditLogConfig | None = None
    # Phase 2.6 - Self-scoped profile delivery
    profile: ProfileConfig | None = None
    # Table review vocabulary (header words + ISO codes) used by ingestion
    # and the source viewer. Required: the rule fails loudly without it.
    table_review: TableReviewConfig
    # Config-driven Word bold/numbered heading rule (no wording in code).
    word_heading_rule: WordHeadingRuleConfig
    # Config-driven context window sizes for ordered-block source viewing.
    source_viewer_context_window: SourceViewerContextWindowConfig

    @model_validator(mode='before')
    @classmethod
    def _derive_runtime_models(cls, data: object) -> object:
        if isinstance(data, Mapping):
            switches = data.get('switches')
            if isinstance(switches, Mapping) and any(
                k not in switches
                for k in (
                    'detailed_tracing_enabled',
                    'usage_metering_enabled',
                    'llm_content_capture_enabled',
                    'identity_directory',
                )
            ):
                raise ValueError('missing required switch')
            return derive_runtime_model_identity(data)
        return data

    @model_validator(mode='after')
    def validate_production_rules(self) -> 'Config':
        if self.app.environment == Environment.PRODUCTION:
            if self.observability.trace_sample_rate < _MIN_PRODUCTION_TRACE_SAMPLE_RATE:
                raise ValueError(
                    f'trace_sample_rate must be >= {_MIN_PRODUCTION_TRACE_SAMPLE_RATE} '
                    f'in production'
                )
            switches = getattr(self, 'switches', None)
            if (
                switches is not None
                and hasattr(switches, 'reranker_enabled')
                and switches.reranker_enabled is False
            ):
                raise ValueError('reranker_enabled must be true in production')
            if switches is not None and getattr(switches, 'identity_directory', None) != 'cognito':
                raise ValueError('identity_directory must be cognito in production')
        return self

    @model_validator(mode='after')
    def validate_binding_rules(self) -> 'Config':
        self._validate_traffic_rules()
        self._validate_lambda_rules()
        self._validate_model_rules()
        self._validate_document_and_ingestion_rules()
        self._validate_access_and_permission_rules()
        self._validate_kpi_rules()
        self._validate_charts_rules()
        self._validate_dashboard_rules()
        self._validate_web_vercel_rules()
        self._validate_golden_set_rules()
        self._validate_source_viewer_switch_rules()
        return self

    def _validate_source_viewer_switch_rules(self) -> None:
        switches = getattr(self, 'switches', None)
        if switches is None:
            return
        ordered_blocks = getattr(switches, 'ordered_blocks', 'legacy_flattened')
        chunk_highlight = getattr(switches, 'chunk_highlight', 'off')
        documents = getattr(self, 'documents', None)
        reprocess_complete = (
            bool(getattr(documents, 'ordered_blocks_reprocess_complete', False))
            if documents is not None
            else False
        )
        if ordered_blocks == 'ordered_blocks_v1' and not reprocess_complete:
            raise ValueError(
                'switches.ordered_blocks=ordered_blocks_v1 requires '
                'documents.ordered_blocks_reprocess_complete=true '
                '(ordered-blocks reprocess job marked complete)'
            )
        if chunk_highlight == 'on' and ordered_blocks != 'ordered_blocks_v1':
            raise ValueError(
                'switches.chunk_highlight=on requires switches.ordered_blocks=ordered_blocks_v1'
            )

    def _validate_traffic_rules(self) -> None:
        traffic = self.traffic
        database = self.database
        switches = self.switches
        if traffic is None:
            return
        if traffic.lambda_reserved_concurrency <= 0:
            raise ValueError('lambda_reserved_concurrency must be above 0')
        if traffic.db_pool_size_per_function < 1:
            raise ValueError('db_pool_size_per_function must be 1 or more')
        if traffic.db_connections_per_request < 1:
            raise ValueError('db_connections_per_request must be 1 or more')
        if traffic.ingestion_max_concurrency < 1:
            raise ValueError('ingestion_max_concurrency must be 1 or more')
        if traffic.ingestion_max_concurrency >= traffic.lambda_reserved_concurrency:
            raise ValueError('ingestion_max_concurrency must be below lambda_reserved_concurrency')
        if (
            switches is not None
            and getattr(switches, 'parallel_steps', True)
            and traffic.db_pool_size_per_function < traffic.db_connections_per_request
        ):
            raise ValueError(
                'db_pool_size_per_function must be at least '
                'db_connections_per_request when parallel_steps is true'
            )
        self._validate_conn_limit(traffic, database)
        if database is not None:
            if traffic.aurora_max_capacity_acu < 1:
                raise ValueError('aurora_max_capacity_acu must be at least 1')
            if traffic.aurora_max_capacity_acu < database.min_capacity_acu:
                raise ValueError('aurora_max_capacity_acu must be at least min_capacity_acu')

    def _validate_conn_limit(
        self, traffic: 'TrafficConfig', database: 'DatabaseConfig | None'
    ) -> None:
        if database is None or database.rds_proxy_enabled:
            return
        connection_limit_per_acu = 100
        needed = traffic.lambda_reserved_concurrency * max(
            traffic.db_pool_size_per_function,
            traffic.db_connections_per_request,
        )
        limit = int(traffic.aurora_max_capacity_acu) * connection_limit_per_acu
        if limit and needed >= limit:
            raise ValueError(
                'lambda_reserved_concurrency times the larger of db_pool_size_per_function '
                'and db_connections_per_request must stay under the Aurora connection limit'
            )

    def _validate_lambda_rules(self) -> None:
        lambda_config = self.lambda_
        traffic = self.traffic
        if lambda_config is None or traffic is None:
            return
        if lambda_config.question_provisioned_concurrency > traffic.lambda_reserved_concurrency:
            raise ValueError(
                'question_provisioned_concurrency must not exceed lambda_reserved_concurrency'
            )

    def _validate_model_rules(self) -> None:  # noqa: PLR0912
        models = self.models
        if models is not None and getattr(models, 'backup_request_enabled', False):
            answer_models = getattr(models, 'answer', None)
            fallbacks = getattr(answer_models, 'primary_fallbacks', None) or []
            if not fallbacks:
                raise ValueError('backup_request_enabled needs fallback 1 of the chosen chain')

        model_ids: list[str] = []
        llm = getattr(self, 'llm', None)
        primary = getattr(llm, 'primary_model', None) if llm is not None else None
        if primary is not None:
            model_ids.append(str(getattr(primary, 'model_id', '')))
        for fallback in getattr(llm, 'fallback_models', None) or []:
            model_ids.append(str(getattr(fallback, 'model_id', '')))
        embedding = getattr(llm, 'embedding_model', None) if llm is not None else None
        if embedding is not None:
            model_ids.append(str(getattr(embedding, 'model_id', '')))
        reranker = getattr(self, 'reranker', None)
        if reranker is not None:
            provider = str(getattr(reranker, 'provider', '') or '')
            model = str(getattr(reranker, 'model', '') or '')
            if model:
                model_ids.append(model if '/' in model or not provider else f'{provider}/{model}')
        answer_cfg = getattr(models, 'answer', None) if models is not None else None
        if answer_cfg is not None:
            for value in [getattr(answer_cfg, 'primary', None), getattr(answer_cfg, 'cheap', None)]:
                if value is not None:
                    model_ids.append(str(value))
            for value in [
                *list(getattr(answer_cfg, 'primary_fallbacks', None) or []),
                *list(getattr(answer_cfg, 'cheap_fallbacks', None) or []),
            ]:
                if value is not None:
                    model_ids.append(str(value))
        embedding_cfg = getattr(models, 'embedding', None) if models is not None else None
        if embedding_cfg is not None and getattr(embedding_cfg, 'primary', None) is not None:
            model_ids.append(str(embedding_cfg.primary))
        rerank_cfg = getattr(models, 'rerank', None) if models is not None else None
        if rerank_cfg is not None and getattr(rerank_cfg, 'primary', None) is not None:
            model_ids.append(str(rerank_cfg.primary))

        model_ids = [item for item in model_ids if item]
        if not model_ids:
            return

        if models is not None and model_ids:
            approved_models = getattr(models, 'approved_models', None) or []
            approved_ids = {
                str(item.model_id) for item in approved_models if getattr(item, 'approved', True)
            }
            if not approved_ids:
                raise ValueError('approved_models must not be empty when models are configured')
            region = getattr(models, 'region', None)
            for model_id in model_ids:
                if model_id not in approved_ids:
                    raise ValueError(f'model {model_id!r} is not approved')
                matching = [item for item in approved_models if str(item.model_id) == model_id]
                if matching and not any(item.is_approved_for(region) for item in matching):
                    raise ValueError(f'model {model_id!r} is not approved for region {region!r}')

        from finsight.core.config.price_table import load_price_table  # noqa: PLC0415

        load_price_table().require_models(model_ids)

    def _validate_document_and_ingestion_rules(self) -> None:
        documents = self.documents
        ingestion = self.ingestion
        if (
            documents is not None
            and documents.delta_tracking
            and ingestion is not None
            and getattr(ingestion, 'chunk_strategy', None) != 'structure_recursive'
        ):
            raise ValueError('delta_tracking requires chunk_strategy structure_recursive')
        if ingestion is not None and documents is not None:
            categories = set(documents.categories or [])
            bad = [
                item for item in (ingestion.llm_context_categories or []) if item not in categories
            ]
            if bad:
                raise ValueError('llm_context_categories entries must be valid categories')
        if documents is not None:
            perm_categories = {
                item.get('id') for item in (self.permissions.categories if self.permissions else [])
            }
            if (
                self.permissions is not None
                and perm_categories
                and set(documents.categories or []) != perm_categories
            ):
                raise ValueError(
                    'documents.categories must match permissions_file categories exactly'
                )
            if not (documents.categories or []):
                raise ValueError('documents.categories must not be empty')

    def _validate_access_and_permission_rules(self) -> None:
        access = self.access
        permissions = self.permissions
        if access is None or permissions is None:
            return
        permission_roles = {item.get('id') for item in (permissions.roles or [])}
        if set(access.roles or []) != permission_roles:
            raise ValueError('access.roles must list every role defined in permissions')
        if hasattr(access, 'role_cache_seconds_privileged'):
            role_cache = getattr(getattr(self, 'caches', None), 'role_cache', None)
            ttl = getattr(role_cache, 'ttl_seconds', None)
            if ttl is not None and access.role_cache_seconds_privileged > ttl:
                raise ValueError('role_cache_seconds_privileged must not exceed role_cache ttl')

    def _validate_kpi_rules(self) -> None:
        kpi = self.kpi
        if kpi is None:
            return

        expected_codes = frozenset(KPI_CODES)
        self._validate_kpi_codes(kpi, expected_codes)
        self._validate_kpi_budget_match(kpi)
        self._validate_kpi_tolerance_keys(kpi, expected_codes)
        self._validate_kpi_page_sizes(kpi)
        self._validate_kpi_rebuild_priority(kpi)
        self._validate_kpi_estimation_methods(kpi, expected_codes)
        self._validate_kpi_tolerance_kinds(kpi, expected_codes)

    def _validate_kpi_codes(self, kpi: 'KpiConfig', expected_codes: frozenset[str]) -> None:
        if kpi.code_set != expected_codes:
            raise ValueError(f'kpi.codes must be exactly the closed set: {sorted(expected_codes)}')

    def _validate_kpi_budget_match(self, kpi: 'KpiConfig') -> None:
        if kpi.budget_vs_actual_match != 'strict':
            raise ValueError("kpi.budget_vs_actual_match must be 'strict'")

    def _validate_kpi_tolerance_keys(
        self, kpi: 'KpiConfig', expected_codes: frozenset[str]
    ) -> None:
        tolerance_codes = frozenset(kpi.tolerances.keys())
        if tolerance_codes != expected_codes:
            raise ValueError(
                f'kpi.tolerances keys must match kpi.codes exactly; '
                f'missing: {sorted(expected_codes - tolerance_codes)}, '
                f'extra: {sorted(tolerance_codes - expected_codes)}'
            )

    def _validate_kpi_page_sizes(self, kpi: 'KpiConfig') -> None:
        if kpi.page_size_default > kpi.page_size_max:
            raise ValueError('kpi.page_size_default must be <= kpi.page_size_max')

    def _validate_kpi_rebuild_priority(self, kpi: 'KpiConfig') -> None:
        if kpi.rebuild_priority not in ('rebuilds', 'background'):
            raise ValueError(
                "kpi.rebuild_priority must be 'rebuilds' or 'background' "
                '(both rank below live questions and uploads)'
            )

    def _validate_kpi_estimation_methods(
        self, kpi: 'KpiConfig', expected_codes: frozenset[str]
    ) -> None:
        estimation_codes = frozenset(kpi.estimation_methods.keys())
        if estimation_codes != expected_codes:
            raise ValueError(
                f'kpi.estimation_methods keys must match kpi.codes exactly; '
                f'missing: {sorted(expected_codes - estimation_codes)}, '
                f'extra: {sorted(estimation_codes - expected_codes)}'
            )

    def _validate_kpi_tolerance_kinds(
        self, kpi: 'KpiConfig', expected_codes: frozenset[str]
    ) -> None:
        for code in expected_codes:
            tolerance = kpi.tolerances[code]  # type: ignore[index]
            kind = tolerance.kind
            if (
                kind == 'percent_of_expected_plus_absolute_floor'
                and isinstance(tolerance, TolerancePercentOfExpectedPlusAbsoluteFloor)
                and tolerance.floor_unit != 'kpi_currency'
            ):
                raise ValueError(
                    f'kpi.tolerances.{code}.floor_unit must be "kpi_currency" '
                    f'for kind percent_of_expected_plus_absolute_floor'
                )
            if (
                kind == 'absolute'
                and isinstance(tolerance, ToleranceAbsolute)
                and tolerance.unit not in ('percentage_points', 'days')
            ):
                raise ValueError(
                    f'kpi.tolerances.{code}.unit must be "percentage_points" or "days" '
                    f'for kind absolute'
                )
            if kind == 'percent_of_expected':
                pass  # only percent field, validated by Field(gt=0)
            elif kind == 'exact_or_needs_review':
                pass  # no numeric fields
            elif kind not in (
                'percent_of_expected_plus_absolute_floor',
                'absolute',
                'percent_of_expected',
                'exact_or_needs_review',
            ):
                raise ValueError(f'kpi.tolerances.{code}.kind: unknown kind {kind!r}')

    def _validate_charts_rules(self) -> None:
        charts = self.charts
        if charts is None:
            return
        kpi = self.kpi
        if kpi is None:
            return

        self._validate_chart_specs(charts)
        self._validate_chart_spec_kpi_coverage(charts, kpi)

    def _validate_chart_specs(self, charts: 'ChartsConfig') -> None:
        expected_kpi_codes = frozenset(KPI_CODES)
        for spec_id, spec in charts.specs.items():
            self._validate_chart_spec_id_match(spec_id, spec)
            self._validate_chart_spec_kpi_codes(spec_id, spec, expected_kpi_codes)
            self._validate_chart_spec_diverging(spec_id, spec)

    def _validate_chart_spec_id_match(self, spec_id: str, spec: 'ChartSpec') -> None:
        if spec_id != spec.chart_id:
            raise ValueError(f'charts.specs.{spec_id}.chart_id must match key: {spec_id}')

    def _validate_chart_spec_kpi_codes(
        self, spec_id: str, spec: 'ChartSpec', expected_kpi_codes: frozenset[str]
    ) -> None:
        for kpi_code in spec.kpi_codes:
            if kpi_code not in expected_kpi_codes:
                raise ValueError(
                    f'charts.specs.{spec_id}.kpi_codes contains unknown KPI code: {kpi_code}'
                )

    def _validate_chart_spec_diverging(self, spec_id: str, spec: 'ChartSpec') -> None:
        if not spec.diverging:
            return
        if spec.chart_type != 'comparison_bar':
            raise ValueError(
                f'charts.specs.{spec_id}: diverging=true only allowed on comparison_bar type'
            )
        if 'budget_vs_actual' not in spec.kpi_codes:
            raise ValueError(
                f'charts.specs.{spec_id}: diverging=true only allowed for budget_vs_actual'
            )

    def _validate_chart_spec_kpi_coverage(self, charts: 'ChartsConfig', kpi: 'KpiConfig') -> None:
        expected_kpi_codes = frozenset(KPI_CODES)
        covered_kpi_codes = set()
        for spec in charts.specs.values():
            covered_kpi_codes.update(spec.kpi_codes)

        missing_kpi_codes = expected_kpi_codes - covered_kpi_codes
        if missing_kpi_codes:
            raise ValueError(
                f'charts.specs must cover all KPI codes; missing: {sorted(missing_kpi_codes)}'
            )

    def _validate_dashboard_rules(self) -> None:
        dashboard = self.dashboard
        if dashboard is None:
            return

        # staleness_badge_enabled must be true (fixed on)
        if dashboard.staleness_badge_enabled is not True:
            raise ValueError('dashboard.staleness_badge_enabled must be true (fixed on)')

        # Validate default_layout kpi_codes resolve to kpi.codes
        kpi = self.kpi
        if kpi is not None:
            expected_kpi_codes = frozenset(KPI_CODES)
            for code in dashboard.default_layout.kpi_codes:
                if code not in expected_kpi_codes:
                    raise ValueError(
                        f'dashboard.default_layout.kpi_codes contains unknown KPI code: {code}'
                    )
            # Check for duplicates
            if len(dashboard.default_layout.kpi_codes) != len(
                set(dashboard.default_layout.kpi_codes)
            ):
                raise ValueError('dashboard.default_layout.kpi_codes must not contain duplicates')

        # Validate default_layout charts resolve to charts.specs
        charts = self.charts
        if charts is not None:
            expected_chart_ids = frozenset(charts.specs.keys())
            for chart_entry in dashboard.default_layout.charts:
                if chart_entry.chart_id not in expected_chart_ids:
                    raise ValueError(
                        f'dashboard.default_layout.charts contains unknown '
                        f'chart_id: {chart_entry.chart_id}'
                    )
            # Check for duplicates
            chart_ids = [c.chart_id for c in dashboard.default_layout.charts]
            if len(chart_ids) != len(set(chart_ids)):
                raise ValueError(
                    'dashboard.default_layout.charts must not contain duplicate chart_ids'
                )

    def _validate_web_vercel_rules(self) -> None:
        web = self.web
        if web is None:
            return
        vercel = web.vercel
        if vercel is None:
            return

        # sync_enabled must be true (fixed on)
        if vercel.sync_enabled is not True:
            raise ValueError('web.vercel.sync_enabled must be true (fixed on)')

        # log_forwarding_enabled must be true (fixed on)
        if vercel.log_forwarding_enabled is not True:
            raise ValueError('web.vercel.log_forwarding_enabled must be true (fixed on)')

        # never_log_file must be non-empty
        if not vercel.never_log_file:
            raise ValueError('web.vercel.never_log_file must be non-empty')

    def _validate_golden_set_rules(self) -> None:
        golden_set = self.golden_set
        if golden_set is None:
            return

        # kpi_questions_path must be under tests/golden/questions/
        path = golden_set.kpi_questions_path
        if not path.startswith('tests/golden/questions/'):
            raise ValueError(
                f'golden_set.kpi_questions_path must be under tests/golden/questions/: {path}'
            )

    @property
    def source_viewer_signing_key(self) -> str:
        docs = getattr(self, 'documents', None)
        if docs is not None and getattr(docs, 'source_viewer_signing_key', None):
            return docs.source_viewer_signing_key  # type: ignore[no-any-return]
        raise ValueError('SOURCE_VIEWER_SIGNING_KEY must be configured')

    @property
    def source_viewer_secret(self) -> str:
        return self.source_viewer_signing_key

    @property
    def signing_key(self) -> str:
        return self.source_viewer_signing_key

    @property
    def citation_signing_key(self) -> str:
        return self.source_viewer_signing_key
