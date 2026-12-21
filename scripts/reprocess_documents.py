#!/usr/bin/env python3
"""Backfill document_tables for existing document versions (issue #560).

Reads the source object, extracts tables via the configured reader/page router,
normalizes them, and upserts them through the document table repository.
This does NOT change document version state and does NOT re-chunk/re-embed.

Usage:
    uv run python scripts/reprocess_documents.py \
        --environment prod \
        --target company_id:document_id:version_id:filename

`filename` may be `_` to resolve it from the document repository.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import logging
from types import SimpleNamespace
from typing import Any

from finsight.composition import build_container
from finsight.core.config import load_config
from finsight.domain.services.document_table_normalizer import normalize_reader_tables

logger = logging.getLogger('reprocess_documents')

_CONFIG_ENVIRONMENT_ALIASES = {'dev': 'development', 'prod': 'production'}


def config_environment(environment: str) -> str:
    """Map CLI environment aliases to the names accepted by the config loader."""
    return _CONFIG_ENVIRONMENT_ALIASES.get(environment, environment)


def parse_target(raw: str) -> dict[str, str]:
    parts = [part.strip() for part in raw.split(':', 3)]
    expected_parts = 4
    if len(parts) != expected_parts or any(not part for part in parts):
        raise ValueError('target must be company_id:document_id:version_id:filename')
    company_id, document_id, version_id, filename = parts
    return {
        'company_id': company_id,
        'document_id': document_id,
        'version_id': version_id,
        'filename': filename,
    }


def build_reprocess_context(
    *, company_id: str, document_id: str, version_id: str, filename: str
) -> SimpleNamespace:
    key = f'{company_id}/documents/{document_id}/versions/{version_id}/{filename}'
    return SimpleNamespace(
        company_id=company_id,
        document_id=document_id,
        version_id=version_id,
        key=key,
    )


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def _load_filename_from_repo(
    container: Any, *, company_id: str, version_id: str
) -> str | None:
    repo = getattr(container, 'document_repository', None)
    getter = getattr(repo, 'get_document_version', None) if repo is not None else None
    if not callable(getter):
        return None
    version = await getter(company_id, version_id)
    if version is None:
        return None
    for attr in ('filename', 'file_name', 'original_filename'):
        value = getattr(version, attr, None)
        if value:
            return str(value)
    if isinstance(version, dict):
        for key in ('filename', 'file_name', 'original_filename'):
            value = version.get(key)
            if value:
                return str(value)
    return None


def _tables_from_reader_result(reader_result: Any) -> list[Any]:
    if reader_result is None:
        return []
    if isinstance(reader_result, dict):
        tables = reader_result.get('tables') or reader_result.get('document_tables')
        return list(tables) if isinstance(tables, list) else []
    tables = getattr(reader_result, 'tables', None)
    return list(tables) if isinstance(tables, list) else []


def _select_reader(container: Any) -> Any:
    """Find the configured page router/reader exposed by the composition root."""
    scopes = (
        container,
        getattr(container, 'ingestion', None),
        getattr(container, 'reader_registry', None),
    )
    for scope in scopes:
        if scope is None:
            continue
        for attr in ('page_router', 'reader', 'document_reader', 'primary_reader'):
            value = getattr(scope, attr, None)
            if value is not None and callable(getattr(value, 'read', None)):
                return value
    return None


def _source_getter(storage: Any) -> Any:
    for name in ('get_object', 'download', 'fetch', 'read_object', 'read'):
        value = getattr(storage, name, None)
        if callable(value):
            return value
    raise TypeError('object_storage cannot provide source bytes for reprocess')


def _resolve_reader(container: Any, name: str) -> Any:
    registry = getattr(container, 'reader_registry', None)
    if registry is None:
        raise ValueError(f'Unknown reader {name!r}: no reader registry is available')
    for attr in (name, f'{name}_reader', name.lower(), name.lower().replace('_', '')):
        value = getattr(registry, attr, None)
        if value is not None and callable(getattr(value, 'read', None)):
            return value
    raise ValueError(f'Unknown reader {name!r}')


async def _read_tables(
    container: Any,
    *,
    key: str,
    company_id: str,
    filename: str,
    forced_reader: Any = None,
) -> Any:
    reader = forced_reader or _select_reader(container)
    storage = getattr(container, 'object_storage', None)
    if reader is None or storage is None:
        raise RuntimeError('No configured reader/object_storage available for reprocess')

    data = await _maybe_await(_source_getter(storage)(company_id, key))
    kwargs: dict[str, Any] = {
        'key': key,
        'file_path': key,
        'filename': filename,
        'file_name': filename,
    }
    if forced_reader is not None:
        kwargs['force_reader'] = forced_reader
    return await _maybe_await(reader.read(company_id, data, **kwargs))


async def backfill_one(container: Any, target: dict[str, str], *, reader: Any = None) -> int:
    filename = target.get('filename')
    if not filename or filename == '_':
        found = await _load_filename_from_repo(
            container,
            company_id=target['company_id'],
            version_id=target['version_id'],
        )
        if not found:
            raise RuntimeError(f'Could not resolve filename for {target}')
        filename = found

    context = build_reprocess_context(
        company_id=target['company_id'],
        document_id=target['document_id'],
        version_id=target['version_id'],
        filename=filename,
    )
    logger.info('Reading %s', context.key)
    reader_result = await _read_tables(
        container,
        key=context.key,
        company_id=context.company_id,
        filename=filename,
        forced_reader=reader,
    )
    raw_tables = _tables_from_reader_result(reader_result)
    if not raw_tables:
        logger.info('No tables found for %s', context.key)
        return 0

    table_repo = getattr(container, 'document_table_repository', None)
    if table_repo is None:
        raise RuntimeError('document_table_repository is required to persist tables')

    normalized = normalize_reader_tables(
        reader_result,
        company_id=target['company_id'],
        document_id=target['document_id'],
        version_id=target['version_id'],
    )
    saved = await table_repo.upsert_document_tables(target['company_id'], normalized)
    count = len(saved) if isinstance(saved, list) else len(normalized)
    logger.info('Persisted %s tables for %s', count, context.key)
    return count


async def run_targets(
    *, environment: str, targets: list[dict[str, str]], reader_name: str | None = None
) -> int:
    config = load_config(config_environment(environment))
    container = build_container(config=config)
    forced_reader = _resolve_reader(container, reader_name) if reader_name else None
    failures = 0
    for target in targets:
        try:
            count = await backfill_one(container, target, reader=forced_reader)
            if count == 0:
                logger.warning('No tables persisted for %s', target['version_id'])
        except Exception:
            logger.exception('Backfill failed for %s', target)
            failures += 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--environment', required=True, choices=['dev', 'test', 'staging', 'prod'])
    parser.add_argument(
        '--target',
        action='append',
        required=True,
        help="company_id:document_id:version_id:filename (filename '_' resolves from DB)",
    )
    parser.add_argument(
        '--reader',
        default=None,
        help='Force a registered reader (for example textract) for every target',
    )
    parser.add_argument('--log-level', default='INFO')
    args = parser.parse_args(argv)

    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))
    targets = [parse_target(raw) for raw in args.target]
    return asyncio.run(
        run_targets(
            environment=args.environment,
            targets=targets,
            reader_name=args.reader,
        )
    )


if __name__ == '__main__':
    raise SystemExit(main())
