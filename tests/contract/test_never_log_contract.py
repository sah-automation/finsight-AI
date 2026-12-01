"""Contract: one shared never-log deny-list for the backend and the web BFF.

``config/never_log.yaml`` is the single source of truth. The Python backend
loads it through the config layer, and the web BFF's eight-field allow-list is
declared in ``web/src/lib/logging/allow-list.json``. This contract fails if
either consumer drifts, if the allow-list intersects the deny-list, or if the
allow-list admits a raw company/user identifier instead of its hashed form.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from finsight.core.config.loader import (
    ConfigError,
    load_never_log_deny_fields,
    validate_never_log_file,
)
from finsight.core.logging.redaction import SENSITIVE_FIELD_NAMES

REPO_ROOT = Path(__file__).resolve().parents[2]
NEVER_LOG_PATH = REPO_ROOT / 'config' / 'never_log.yaml'
WEB_ALLOW_LIST_PATH = REPO_ROOT / 'web' / 'src' / 'lib' / 'logging' / 'allow-list.json'

TICKET_ALLOWED_FIELDS = frozenset(
    {
        'request_id',
        'user_id_hash',
        'company_id_hash',
        'role',
        'endpoint',
        'status_code',
        'latency_ms',
        'cache_hit',
    }
)

# Content that must never reach a log record, whichever consumer emits it.
REQUIRED_DENIED_FIELDS = frozenset(
    {
        'answer',
        'answer_text',
        'chunk_text',
        'document_text',
        'prompt',
        'question',
        'question_text',
        'raw_text',
    }
)


def _never_log_document() -> dict[str, Any]:
    document = yaml.safe_load(NEVER_LOG_PATH.read_text(encoding='utf-8'))
    assert isinstance(document, dict), 'never_log.yaml must be a mapping'
    return document


def _web_allow_list() -> list[str]:
    document = json.loads(WEB_ALLOW_LIST_PATH.read_text(encoding='utf-8'))
    fields = document.get('fields')
    assert isinstance(fields, list), 'allow-list.json must contain a fields list'
    return fields


class TestNeverLogFile:
    def test_backend_deny_list_is_the_shared_file(self) -> None:
        assert load_never_log_deny_fields() == SENSITIVE_FIELD_NAMES
        assert frozenset(_never_log_document()['deny_fields']) == SENSITIVE_FIELD_NAMES

    def test_required_content_terms_are_denied(self) -> None:
        assert REQUIRED_DENIED_FIELDS <= SENSITIVE_FIELD_NAMES

    def test_configured_path_is_repo_relative_and_readable(self) -> None:
        path = validate_never_log_file('config/never_log.yaml', REPO_ROOT / 'config')
        assert path == NEVER_LOG_PATH

        with pytest.raises(ConfigError, match='repo-relative'):
            validate_never_log_file('/etc/passwd', REPO_ROOT / 'config')
        with pytest.raises(ConfigError, match='repo-relative'):
            validate_never_log_file('../never_log.yaml', REPO_ROOT / 'config')
        with pytest.raises(ConfigError, match='not readable'):
            validate_never_log_file('config/missing-never-log.yaml', REPO_ROOT / 'config')

    def test_file_is_versioned_and_fields_are_unique_lower_case(self) -> None:
        document = _never_log_document()
        assert document['version'] == 1
        fields = document['deny_fields']
        assert fields, 'deny_fields must not be empty'
        assert len(fields) == len(set(fields))
        assert all(isinstance(field, str) and field == field.lower() for field in fields)

    @pytest.mark.parametrize(
        ('filename', 'content'),
        [
            ('missing.yaml', None),
            ('bad-version.yaml', 'version: 2\ndeny_fields: [question]\n'),
            ('empty.yaml', 'version: 1\ndeny_fields: []\n'),
            ('upper.yaml', 'version: 1\ndeny_fields: [Question]\n'),
            ('duplicate.yaml', 'version: 1\ndeny_fields: [question, question]\n'),
        ],
    )
    def test_malformed_file_fails_loudly(
        self, tmp_path: Path, filename: str, content: str | None
    ) -> None:
        path = tmp_path / 'never_log.yaml'
        if content is not None:
            path.write_text(content, encoding='utf-8')

        with pytest.raises(ConfigError):
            load_never_log_deny_fields(config_dir=str(tmp_path))


class TestWebAllowList:
    def test_exactly_the_ticket_fields_are_emittable(self) -> None:
        assert frozenset(_web_allow_list()) == TICKET_ALLOWED_FIELDS
        assert json.loads(WEB_ALLOW_LIST_PATH.read_text(encoding='utf-8'))['version'] == 1

    def test_allow_list_never_intersects_the_deny_list(self) -> None:
        assert frozenset(_web_allow_list()).isdisjoint(SENSITIVE_FIELD_NAMES)

    def test_raw_identifiers_are_not_emittable(self) -> None:
        allowed = frozenset(_web_allow_list())
        for raw_field in ('company_id', 'user_id', 'email', 'company_name', 'question'):
            assert raw_field not in allowed

    def test_hashed_identifiers_are_emittable(self) -> None:
        allowed = frozenset(_web_allow_list())
        assert {'user_id_hash', 'company_id_hash'} <= allowed
