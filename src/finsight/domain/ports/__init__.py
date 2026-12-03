"""Domain ports."""

from __future__ import annotations

from .answer_cache import AnswerCache
from .audit_log import AuditLog
from .change_event_publisher import ChangeEventPublisher
from .chunk_repository import ChunkRepository
from .company_repository import CompanyRepository
from .dashboard_layout_repository import (
    DashboardLayoutRepository,
    DashboardLayoutRepositoryPort,
    LayoutChart,
    LayoutConflictError,
    LayoutDraft,
    LayoutRecord,
    VisibleIds,
)
from .document_reader import DocumentReader
from .document_repository import DocumentRepository
from .document_table_repository import DocumentTableRepository
from .embedding_provider import EmbeddingGateway, EmbeddingProvider, Embeddings
from .hybrid_search import HybridSearch, HybridSearchPort, VectorSearch
from .job_progress_port import JobProgressPort
from .job_repository import JobRepository
from .kpi_rebuild_state import KpiRebuildState, KpiRebuildStatePort
from .kpi_repository import KpiRepository, KpiRepositoryPort
from .llm_gateway import LLM, LLMGateway
from .metering_port import MeteringPort
from .metering_read import (
    CostQueryPort,
    CostReadPort,
    MeteringQuery,
    MeteringRead,
    MeteringReadPort,
)
from .metric_repository import MetricRepository, MetricsRepository
from .notification_preferences_port import (
    NotificationPreference,
    NotificationPreferencesPort,
    NotificationPreferencesRepository,
)
from .object_storage import ObjectStorage
from .observability_exporter_port import ObservabilityExporterPort
from .partition_gateway import PartitionGateway, PartitionManager
from .partition_metadata_repository import PartitionMetadataRepository
from .provider_bill_source import ProviderBillSource
from .queue_port import Queue, QueuePort
from .reranker import Reranker, RerankerPort
from .secrets_provider import SecretsProvider
from .tracing_port import TracingPort
from .unit_of_work import UnitOfWork
from .user_repository import UserRepository
from .vector_store_port import VectorSearchPort, VectorStorePort, VectorWritePort
from .vector_write import VectorWrite
from .virus_scanner import VirusScanner
from .waiting_line import QueueLine, WaitingLine, WaitingLinePort

# Compatibility aliases.
DocumentTablesRepository = DocumentTableRepository
DocumentTablesRepositoryPort = DocumentTableRepository
TableRepository = DocumentTableRepository
TablesRepository = DocumentTableRepository

__all__ = [
    'LLM',
    'AnswerCache',
    'AuditLog',
    'ChangeEventPublisher',
    'ChunkRepository',
    'CompanyRepository',
    'CostQueryPort',
    'CostReadPort',
    'DashboardLayoutRepository',
    'DashboardLayoutRepositoryPort',
    'DocumentReader',
    'DocumentRepository',
    'DocumentTableRepository',
    'DocumentTablesRepository',
    'DocumentTablesRepositoryPort',
    'EmbeddingGateway',
    'EmbeddingProvider',
    'Embeddings',
    'HybridSearch',
    'HybridSearchPort',
    'JobProgressPort',
    'JobRepository',
    'KpiRebuildState',
    'KpiRebuildStatePort',
    'KpiRepository',
    'KpiRepositoryPort',
    'LLMGateway',
    'LayoutChart',
    'LayoutConflictError',
    'LayoutDraft',
    'LayoutRecord',
    'MeteringPort',
    'MeteringQuery',
    'MeteringRead',
    'MeteringReadPort',
    'MetricRepository',
    'MetricsRepository',
    'NotificationPreference',
    'NotificationPreferencesPort',
    'NotificationPreferencesRepository',
    'ObjectStorage',
    'ObservabilityExporterPort',
    'PartitionGateway',
    'PartitionManager',
    'PartitionMetadataRepository',
    'ProviderBillSource',
    'Queue',
    'QueueLine',
    'QueuePort',
    'Reranker',
    'RerankerPort',
    'SecretsProvider',
    'TableRepository',
    'TablesRepository',
    'TracingPort',
    'UnitOfWork',
    'UserRepository',
    'VectorSearch',
    'VectorSearchPort',
    'VectorStorePort',
    'VectorWrite',
    'VectorWritePort',
    'VirusScanner',
    'VisibleIds',
    'WaitingLine',
    'WaitingLinePort',
]
