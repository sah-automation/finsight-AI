"""Reprocess Lambda worker entrypoint.

Triggered by SQS messages on the reprocessing queue.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from finsight.composition import build_container
from finsight.core.config import load_config

logger = logging.getLogger('reprocess_worker')
logging.basicConfig(level=logging.INFO)


def _build_reprocess_use_case() -> Any:
    """Build the reprocess use case with production config."""
    config = load_config('production')
    container = build_container(config=config)
    return container.reprocess_use_case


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


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Process SQS messages containing reprocess requests."""
    logger.info('Reprocess worker invoked, event keys: %s', list(event.keys()))
    logger.info('Event: %s', json.dumps(event, default=str)[:2000])

    records = event.get('Records', [])
    logger.info('Reprocess worker invoked with %s records', len(records))

    use_case = _build_reprocess_use_case()
    results = []

    for record in records:
        try:
            body = json.loads(record['body'])
            results.append(_process_record(body, use_case))
        except Exception as e:
            logger.exception('Reprocess failed for record: %s', record)
            results.append({'status': 'error', 'error': str(e)})

    return {'statusCode': 200, 'body': json.dumps({'results': results})}
