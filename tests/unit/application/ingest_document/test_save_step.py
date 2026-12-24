from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from finsight.application.ingest_document.save_step import SaveStep
from finsight.core.errors import DatabaseError
from finsight.domain.entities.metric import Metric
from finsight.domain.services.kpi_computation_service import KpiComputationService
from finsight.domain.value_objects.reader_result import ReaderResult
from tests.support.table_review import review_policy


class _FakeDocRepo:
    def __init__(self) -> None:
        self.saved = []
        self.superseded = []

    async def upsert_document_version(self, company_id: Any, version: Any) -> Any:
        self.saved.append(version)
        return version

    async def supersede_previous_versions(
        self, company_id: Any, document_id: Any, keep_version_id: Any
    ) -> None:
        self.superseded.append((company_id, document_id, keep_version_id))


class _FakeChunkRepo:
    def __init__(self) -> None:
        self.saved = []

    async def upsert_chunks(self, company_id: Any, chunks: Any) -> Any:
        self.saved.extend(chunks)
        return chunks


class _FakeVectorWrite:
    def __init__(self) -> None:
        self.saved = []

    async def upsert_vectors(self, company_id: Any, vectors: Any) -> Any:
        self.saved.extend(vectors)
        return vectors


class _FakeMetricRepo:
    def __init__(self) -> None:
        self.saved = []

    async def upsert_metrics(self, company_id: Any, metrics: Any) -> Any:
        self.saved.extend(metrics)
        return metrics


class _FakeTableRepo:
    def __init__(self) -> None:
        self.saved = []

    async def upsert_document_tables(self, company_id: Any, tables: Any) -> Any:
        self.saved.extend(tables)
        return tables


class _ListMetricRepo(_FakeMetricRepo):
    def __init__(self) -> None:
        super().__init__()
        self.queried: list[Any] = []

    async def list_metrics(self, company_id: Any, *args: Any, **kwargs: Any) -> list[Any]:
        self.queried.append((company_id, args, kwargs))
        return list(self.saved)


class _FailingMetricRepo(_FakeMetricRepo):
    async def upsert_metrics(self, company_id: Any, metrics: Any) -> Any:
        raise DatabaseError('metric write failed')


class _KpiRepo:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    async def upsert_batch(
        self, rows: list[dict[str, Any]], *, company_id: Any = None, **kwargs: Any
    ) -> int:
        self.rows.extend(rows)
        return len(rows)


class _FakeUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    async def begin(self) -> Any:
        return self

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class _FakeAnswerCache:
    def __init__(self) -> None:
        self.cleared = []

    async def clear_company(self, company_id: Any) -> None:
        self.cleared.append(company_id)


class _FakePublisher:
    def __init__(self) -> None:
        self.published = []

    async def publish(self, company_id: Any, event: Any) -> None:
        self.published.append(event)

    async def publish_many(self, company_id: Any, events: Any) -> None:
        self.published.extend(events)


def test_save_step_persists_all_artifacts() -> None:
    doc_repo = _FakeDocRepo()
    chunk_repo = _FakeChunkRepo()
    vector_write = _FakeVectorWrite()
    metric_repo = _FakeMetricRepo()
    table_repo = _FakeTableRepo()
    answer_cache = _FakeAnswerCache()
    publisher = _FakePublisher()

    step = SaveStep(
        document_repository=doc_repo,
        chunk_repository=chunk_repo,
        vector_write=vector_write,
        metric_repository=metric_repo,
        document_table_repository=table_repo,
        answer_cache=answer_cache,
        change_event_publisher=publisher,
        config=None,
        review_policy=review_policy(),
    )
    ctx = SimpleNamespace(
        company_id='co',
        version_id='v1',
        document_id='doc1',
        key='co/documents/doc1/versions/v1',
        version=SimpleNamespace(document_id='doc1', state='processing'),
        chunks=['chunk1', 'chunk2'],
        chunk_entities=[SimpleNamespace(chunk_id='c1'), SimpleNamespace(chunk_id='c2')],
        vectors=[[0.1, 0.2], [0.3, 0.4]],
        metrics=[{'name': 'Revenue', 'value': 100, 'currency': 'USD', 'units': 'USD'}],
        tables=[{'rows': [['a', '1']]}],
        document_tables=[{'rows': [['a', '1']]}],
    )

    result = asyncio.run(step.run(ctx))

    assert result is ctx
    assert len(doc_repo.superseded) == 1
    assert len(chunk_repo.saved) == 2
    assert len(vector_write.saved) == 2
    assert len(metric_repo.saved) == 1
    assert len(table_repo.saved) == 1
    assert answer_cache.cleared == ['co']
    assert len(publisher.published) >= 1
    assert ctx.status == 'committed'
    assert ctx.committed is True


def test_save_step_idempotent_on_committed_version() -> None:
    doc_repo = _FakeDocRepo()
    step = SaveStep(
        document_repository=doc_repo,
        chunk_repository=None,
        vector_write=None,
        config=None,
        review_policy=review_policy(),
    )
    ctx = SimpleNamespace(
        company_id='co',
        version_id='v1',
        document_id='doc1',
        key='co/documents/doc1/versions/v1',
        version=SimpleNamespace(document_id='doc1', state='committed'),
        chunks=['chunk1'],
        chunk_entities=[SimpleNamespace(chunk_id='c1')],
        vectors=[[0.1, 0.2]],
        metrics=[{'name': 'Revenue', 'value': 100}],
        document_tables=[{'rows': [['a', '1']]}],
    )

    result = asyncio.run(step.run(ctx))

    assert result is ctx
    assert ctx.committed is True
    assert ctx.idempotent is True
    assert ctx.idempotent_noop is True
    assert ctx.chunk_count == 1
    assert ctx.vector_count == 1
    assert ctx.no_duplicate_side_effects is True
    # Should not have called the repository
    assert len(doc_repo.saved) == 0


def test_save_step_uses_unit_of_work_transaction() -> None:
    doc_repo = _FakeDocRepo()
    uow = SimpleNamespace()
    uow.begin = lambda: None
    uow.commit = lambda: None
    uow.rollback = lambda: None

    step = SaveStep(
        document_repository=doc_repo,
        chunk_repository=None,
        vector_write=None,
        config=None,
        unit_of_work=uow,
    )
    ctx = SimpleNamespace(
        company_id='co',
        version_id='v1',
        document_id='doc1',
        key='co/documents/doc1/versions/v1',
        version=SimpleNamespace(document_id='doc1', state='processing'),
        chunks=['chunk1'],
        chunk_entities=[SimpleNamespace(chunk_id='c1')],
        vectors=[[0.1, 0.2]],
        metrics=[],
        document_tables=[],
    )

    result = asyncio.run(step.run(ctx))

    assert result is ctx
    assert ctx.status == 'committed'


def _financial_context() -> SimpleNamespace:
    return SimpleNamespace(
        company_id='co-1',
        version_id='v1',
        document_id='doc-1',
        key='co-1/documents/doc-1/versions/v1',
        version=SimpleNamespace(
            document_id='doc-1',
            state='processing',
            period='2025-Q1',
            currency='USD',
            units='USD',
        ),
        chunks=['chunk1'],
        chunk_entities=[SimpleNamespace(chunk_id='c1', text='Revenue 100')],
        vectors=[[0.1, 0.2]],
        metrics=[],
        document_tables=[],
        reader_result=ReaderResult(
            text='',
            tables=[
                {
                    'page': 1,
                    'table_id': 't1',
                    'headers': ['Metric', '2025-Q1'],
                    'rows': [['Revenue', '100'], ['Operating Expenses', '40']],
                }
            ],
            page_numbers=[1],
        ),
    )


def test_save_step_normalizes_metrics_then_materializes_kpis() -> None:
    metric_repo = _ListMetricRepo()
    kpi_repo = _KpiRepo()
    unit_of_work = _FakeUnitOfWork()
    step = SaveStep(
        metric_repository=metric_repo,
        kpi_repository=kpi_repo,
        kpi_computation_service=KpiComputationService('rule-v1'),
        document_table_repository=_FakeTableRepo(),
        unit_of_work=unit_of_work,
        config=None,
        review_policy=review_policy(),
    )

    result = asyncio.run(step.run(_financial_context()))

    assert result.status == 'committed'
    assert metric_repo.saved
    assert all(isinstance(metric, Metric) for metric in metric_repo.saved)
    assert {str(metric.name) for metric in metric_repo.saved} >= {
        'revenue',
        'operating_expenses',
    }
    assert all(str(metric.company_id) == 'co-1' for metric in metric_repo.saved)
    assert all(metric.version_id == 'v1' for metric in metric_repo.saved)
    assert result.metric_count == len(metric_repo.saved)
    assert result.kpi_count >= 1
    assert kpi_repo.rows
    assert unit_of_work.commits == 1
    assert unit_of_work.rollbacks == 0


def test_save_step_rolls_back_when_metric_persistence_fails() -> None:
    unit_of_work = _FakeUnitOfWork()
    step = SaveStep(
        metric_repository=_FailingMetricRepo(),
        document_table_repository=_FakeTableRepo(),
        unit_of_work=unit_of_work,
        config=None,
        review_policy=review_policy(),
    )

    with pytest.raises(DatabaseError, match='metric write failed'):
        asyncio.run(step.run(_financial_context()))

    assert unit_of_work.commits == 0
    assert unit_of_work.rollbacks >= 1
