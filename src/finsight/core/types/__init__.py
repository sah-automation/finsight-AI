# Core Types - Shared IDs, enums, and type definitions

from __future__ import annotations

from enum import StrEnum
from typing import NewType

from pydantic import BaseModel

from .partition_status import PartitionStatus

# ============================================================
# Strongly-typed IDs (NewType for static checking, runtime is str)
# ============================================================

CompanyId = NewType('CompanyId', str)
UserId = NewType('UserId', str)
DocumentId = NewType('DocumentId', str)
ChunkId = NewType('ChunkId', str)
JobId = NewType('JobId', str)
MetricId = NewType('MetricId', str)
AnswerId = NewType('AnswerId', str)
RecommendationId = NewType('RecommendationId', str)
ReportId = NewType('ReportId', str)
TraceId = NewType('TraceId', str)
SessionId = NewType('SessionId', str)
RunId = NewType('RunId', str)
StateKey = NewType('StateKey', str)
StepId = NewType('StepId', str)


# ============================================================
# Enums
# ============================================================


class Role(StrEnum):
    """User roles in the system."""

    EXECUTIVE_LEADERSHIP = 'executive_leadership'
    CORPORATE_FINANCE_PLANNERS = 'corporate_finance_planners'
    AUDIT_COMPLIANCE = 'audit_compliance'
    COMPANY_ADMIN = 'company_admin'


class Category(StrEnum):
    """Data categories for permissions."""

    FINANCIALS = 'financials'
    METRICS = 'metrics'
    FORECASTS = 'forecasts'
    RISKS = 'risks'
    DECISIONS = 'decisions'
    DOCUMENTS = 'documents'
    AUDIT = 'audit'


class DocumentCategory(StrEnum):
    """Document categories (exactly 6 categories)."""

    INVOICE = 'invoice'
    BANK_STATEMENT = 'bank_statement'
    FINANCIAL_STATEMENT = 'financial_statement'
    BUDGET = 'budget'
    CONTRACT = 'contract'
    BOARD_REPORT = 'board_report'


class DocumentStatus(StrEnum):
    """Document lifecycle status."""

    UPLOADING = 'uploading'
    PROCESSING = 'processing'
    COMMITTED = 'committed'
    FAILED = 'failed'
    DELETED = 'deleted'
    PURGED = 'purged'


class JobStatus(StrEnum):
    """Ingestion job status."""

    QUEUED = 'queued'
    PROCESSING = 'processing'
    COMMITTED = 'committed'
    FAILED = 'failed'
    RETRYING = 'retrying'


class Action(StrEnum):
    """Permission actions."""

    READ = 'read'
    WRITE = 'write'
    DELETE = 'delete'
    APPROVE = 'approve'
    UPLOAD = 'upload'
    UPDATE = 'update'
    RESTORE = 'restore'
    PURGE = 'purge'
    MANAGE_USERS = 'manage_users'
    MANAGE_SETTINGS = 'manage_settings'
    VIEW_AUDIT_LOG = 'view_audit_log'
    VIEW_ORIGINAL = 'view_original'
    DASHBOARD_VIEW = 'dashboard_view'
    DASHBOARD_EDIT_LAYOUT = 'dashboard_edit_layout'
    CHART_EXPORT = 'chart_export'
    KPI_VIEW = 'kpi_view'
    KPI_EXPORT = 'kpi_export'
    VIEW_COST = 'view_cost'
    DOCUMENT_PURGE = 'document_purge'
    ADMIN = 'admin'


class UploadType(StrEnum):
    """Document upload types - only new and update (delete via lifecycle)."""

    NEW = 'new'
    UPDATE = 'update'


__all__ = [
    'Action',
    'AnswerId',
    'Category',
    'ChunkId',
    'CompanyId',
    'DocumentCategory',
    'DocumentId',
    'DocumentStatus',
    'JobId',
    'JobStatus',
    'MetricId',
    'PartitionStatus',
    'RecommendationId',
    'ReportId',
    'RequestContext',
    'Role',
    'RunId',
    'SessionId',
    'StateKey',
    'StepId',
    'TraceId',
    'UploadType',
    'UserId',
]
# ============================================================
# Request Context (passed through application layer)
# ============================================================


class RequestContext(BaseModel):
    """Context for a request - already validated by entrypoint."""

    company_id: CompanyId
    user_id: UserId
    role: Role
    trace_id: TraceId
    permissions: dict[DocumentCategory, list[Action]]  # What this role can do
    access_scope: list[DocumentCategory]  # Document categories this request can access

    model_config = {'frozen': True}
