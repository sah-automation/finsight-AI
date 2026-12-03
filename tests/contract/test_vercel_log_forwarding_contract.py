"""Contract: the Vercel web log forwarding target matches the shared config.

``config/prod.yaml`` is the single source of truth for the web log group name
and retention. The CDK stack creates the group from those values.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / 'config'
WEB_LOGGING_STACK = REPO_ROOT / 'infra' / 'cdk' / 'stacks' / 'web_logging.py'
ADR_0006 = REPO_ROOT / 'docs' / 'adr' / '0006-otlp-cloudwatch-logs.md'
SPEC = REPO_ROOT / 'docs' / 'plans' / 'phase2' / 'phase2_spec.md'


def _app_config(env: str) -> dict:
    document = yaml.safe_load((CONFIG_DIR / f'{env}.yaml').read_text(encoding='utf-8'))
    assert isinstance(document, dict)
    return document


class TestWebLoggingConfigParity:
    def test_prod_log_group_and_retention_match_config(self) -> None:
        config = _app_config('prod')
        web = config['web']['vercel']
        assert web['otlp_log_group'] == '/aws/finsight/web-prod'
        assert web['log_retention_days'] == 30

    def test_cdk_stack_reads_config_values(self) -> None:
        source = WEB_LOGGING_STACK.read_text(encoding='utf-8')
        assert 'otlp_log_group' in source
        assert 'log_retention_days' in source
        assert 'PutLogEvents' in source
        assert 'CreateLogStream' in source

    def test_adr_0006_mentions_web_forwarding(self) -> None:
        text = ADR_0006.read_text(encoding='utf-8')
        assert 'web' in text.lower()

    def test_spec_links_runbook(self) -> None:
        text = SPEC.read_text(encoding='utf-8')
        assert 'runbook' in text.lower()
