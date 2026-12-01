"""The one shared never-log deny-list for the Python backend and the web BFF.

The file is repository data (``config/never_log.yaml``), not a deployment
secret: it is packaged beside the Lambda task root and read by both consumers.
Parsing lives here rather than in the config loader so the logging layer never
pulls Pydantic into an import chain that application code is allowed to use.
"""

from __future__ import annotations

import functools
from pathlib import Path

import yaml

NEVER_LOG_FILENAME = 'never_log.yaml'


class NeverLogError(ValueError):
    """The shared never-log deny-list is missing or malformed."""


def resolve_never_log_path(config_dir: Path | str | None = None) -> Path:
    """Locate the shared never-log deny-list.

    Resolution walks the module location first so the Lambda task root wins
    over an unrelated working directory.
    """
    if config_dir is not None:
        candidate = Path(config_dir) / NEVER_LOG_FILENAME
        if candidate.is_file():
            return candidate
        raise NeverLogError(f'Never-log file not found: {candidate}')

    cwd_candidate = Path.cwd() / 'config' / NEVER_LOG_FILENAME
    if cwd_candidate.is_file():
        return cwd_candidate

    for parent in Path(__file__).resolve().parents:
        candidate = parent / 'config' / NEVER_LOG_FILENAME
        if candidate.is_file():
            return candidate
    raise NeverLogError(
        f'Never-log file {NEVER_LOG_FILENAME} not found; expected config/ beside the repo root'
    )


def read_never_log_deny_fields(path: Path) -> frozenset[str]:
    """Parse and validate one never-log file."""
    try:
        with path.open('r', encoding='utf-8') as handle:
            data = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise NeverLogError(f'Invalid YAML in {path}: {exc}') from exc

    if not isinstance(data, dict):
        raise NeverLogError(f'Never-log file {path} must contain a mapping')
    if data.get('version') != 1:
        raise NeverLogError(f'Never-log file {path} must declare version: 1')

    raw_fields = data.get('deny_fields')
    if not isinstance(raw_fields, list) or not raw_fields:
        raise NeverLogError(f'Never-log file {path} must contain a non-empty deny_fields list')

    fields: list[str] = []
    for entry in raw_fields:
        if not isinstance(entry, str) or not entry.strip():
            raise NeverLogError(f'Never-log file {path} has a non-string or empty deny field')
        field = entry.strip()
        if field != field.lower():
            raise NeverLogError(f'Never-log field {field!r} must be lower-case')
        if field in fields:
            raise NeverLogError(f'Never-log field {field!r} is duplicated')
        fields.append(field)
    return frozenset(fields)


@functools.lru_cache(maxsize=4)
def load_never_log_deny_fields(config_dir: Path | str | None = None) -> frozenset[str]:
    """Read the shared deny-list that both the backend and the web BFF enforce.

    Fails loudly on a missing file, a malformed document, duplicate or
    non-lower-case field names, and a missing/empty ``deny_fields`` list.
    """
    return read_never_log_deny_fields(resolve_never_log_path(config_dir))


def validate_never_log_file(relative_path: str, config_dir: Path) -> Path:
    """Assert the configured never-log path is repo-relative and readable."""
    candidate = Path(relative_path)
    if candidate.is_absolute() or '..' in candidate.parts:
        raise NeverLogError('web.vercel.never_log_file must be repo-relative without ".."')

    search_roots = [config_dir.parent, Path.cwd(), *Path(__file__).resolve().parents]
    for root in search_roots:
        path = root / candidate
        if path.is_file():
            read_never_log_deny_fields(path)
            return path
    raise NeverLogError(f'web.vercel.never_log_file is not readable: {relative_path}')
