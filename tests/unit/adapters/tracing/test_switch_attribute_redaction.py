"""Switch-tag redaction tests.

Switch names such as ``question_flow.structured_blocks_enabled`` contain words
that are blocked for *content* fields. They must survive span sanitisation
while actual question/prompt content stays redacted.
"""

from __future__ import annotations

from finsight.adapters.telemetry import _sanitize_attributes


def test_switch_tags_keep_switch_names_but_drop_content_fields() -> None:
    cleaned = _sanitize_attributes(
        {
            'active_switch_values': {
                'question_flow.structured_blocks_enabled': False,
                'models.prompt_cache_enabled': True,
                'models.monthly_budget_per_company': 50,
                'token_verification': 'cognito_jwt',
                'question': 'raw user question',
            },
            'question': 'raw user question',
        }
    )

    tags = cleaned['active_switch_values']
    assert tags['question_flow.structured_blocks_enabled'] is False
    assert tags['models.prompt_cache_enabled'] is True
    assert tags['models.monthly_budget_per_company'] == 50
    assert tags['token_verification'] == 'cognito_jwt'
    assert 'question' not in tags
    assert 'question' not in cleaned
