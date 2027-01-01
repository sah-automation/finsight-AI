"""Reprocess Lambda worker entrypoint.

Triggered by SQS messages on the reprocessing queue.

Uses NullPool to avoid stale connection issues with Neon in Lambda.
Each database operation gets a fresh connection that is closed immediately.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from sqlalchemy.ext.asyncio import (
    async_scoped_session,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from finsight.adapters.repositories.company_repository import PostgresCompanyRepository
from finsight.adapters.repositories.postgres_chunk_repository import PostgresChunkRepository
from finsight.adapters.repositories.postgres_document_repository import (
    PostgresDocumentRepository,
)
from finsight.adapters.repositories.postgres_job_repository import PostgresJobRepository
from finsight.adapters.repositories.postgres_unit_of_work import PostgresUnitOfWork
from finsight.adapters.vector_store.neon_pg_vector_write import NeonPgVectorWrite
from finsight.application.reprocess import Reprocess
from finsight.core.config import load_config

logger = logging.getLogger('reprocess_worker')
logging.basicConfig(level=logging.INFO)

# Module-level NullPool factory (built once on cold start)
_NULLPOOL_FACTORY: Any = None


def _get_nullpool_factory() -> Any:
    """Create or get the NullPool session factory (singleton)."""
    return _initialize_nullpool_factory()


def _initialize_nullpool_factory() -> Any:
    """Initialize the NullPool session factory."""
    # Singleton pattern using module-level variable
    # PLW0603: Using global for singleton initialization is acceptable here
    global _NULLPOOL_FACTORY  # noqa: PLW0603
    if _NULLPOOL_FACTORY is not None:
        return _NULLPOOL_FACTORY

    config = load_config('production')
    vector_store = config.vector_store
    password = vector_store.password
    if hasattr(password, 'get_secret_value'):
        password = password.get_secret_value()
    url = (
        f'postgresql+asyncpg://{vector_store.username}:{password}'
        f'@{vector_store.host}:{vector_store.port}/{vector_store.database}'
    )

    # Create engine with NullPool - no pooling, fresh connection each time
    engine = create_async_engine(
        url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    _NULLPOOL_FACTORY = async_sessionmaker(engine, expire_on_commit=False)
    logger.info('NullPool session factory initialized (cold start)')
    return _NULLPOOL_FACTORY


def _build_reprocess_use_case() -> tuple[Any, Any]:
    """Build a reprocess use case with NullPool session."""
    # Get NullPool session factory
    factory = _get_nullpool_factory()

    # Create scoped session for this task
    session = async_scoped_session(factory, scopefunc=asyncio.current_task)

    # Build repositories with NullPool session
    document_repository = PostgresDocumentRepository(session=session)
    chunk_repository = PostgresChunkRepository(session=session)
    vector_write = NeonPgVectorWrite(session=session)
    job_repository = PostgresJobRepository(session=session)
    company_repository = PostgresCompanyRepository(session=session)
    unit_of_work = PostgresUnitOfWork(session=session)

    instance = Reprocess(
        document_repository=document_repository,
        chunk_repository=chunk_repository,
        vector_write=vector_write,
        job_repository=job_repository,
        company_repository=company_repository,
        unit_of_work=unit_of_work,
    )
    logger.info('Reprocess use case initialized with NullPool (cold start)')
    return instance, session


def _extract_result_fields(result: Any) -> dict[str, Any]:
    """Extract serializable fields from reprocess result."""
    return {
        'company_id': getattr(result, 'company_id', None),
        'processed_companies': getattr(result, 'processed_companies', None),
        'failed_companies': getattr(result, 'failed_companies', None),
        'status': getattr(result, 'status', None),
    }


def _process_record(body: dict[str, Any], use_case: Any) -> dict[str, Any]:
    """Process a single reprocess record."""
    logger.info('Processing reprocess request: %s', body)
    result = asyncio.run(use_case.run(**body))
    fields = _extract_result_fields(result)
    logger.info(
        'Reprocess result: company_id=%s, processed=%s, failed=%s, status=%s',
        fields['company_id'],
        fields['processed_companies'],
        fields['failed_companies'],
        fields['status'],
    )
    return {'status': 'success', 'result': fields}


def _process_records(records: list[dict[str, Any]], use_case: Any) -> list[dict[str, Any]]:
    """Process a list of SQS records."""
    results = []
    for record in records:
        try:
            body = json.loads(record['body'])
            logger.info('Processing record body: %s', body)
            results.append(_process_record(body, use_case))
        except Exception as e:
            logger.exception('Reprocess failed for record: %s', record)
            results.append({'status': 'error', 'error': str(e)})
    return results


def _close_session(session: Any) -> None:
    """Close the scoped session."""
    try:
        session.remove()
    except Exception:
        logger.exception('Failed to remove scoped session')


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Process SQS messages containing reprocess requests."""
    logger.info('Reprocess worker invoked, event keys: %s', list(event.keys()))
    logger.info('Event: %s', json.dumps(event, default=str)[:2000])

    records = event.get('Records', [])
    logger.info('Reprocess worker invoked with %s records', len(records))

    if not records:
        logger.warning('No records in event, returning early')
        return {'statusCode': 200, 'body': json.dumps({'results': []})}

    use_case, session = _build_reprocess_use_case()
    try:
        results = _process_records(records, use_case)
    finally:
        _close_session(session)

    logger.info('Reprocess worker completed, results: %s', results)
    return {'statusCode': 200, 'body': json.dumps({'results': results})}
