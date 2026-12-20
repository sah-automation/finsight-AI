"""Self-hosted placeholder alias resolution.

The config-switch guide (§4) mandates ``self_hosted/open_model_small`` as
fallback 3 — "final safety net (in-region, open-source)" — and the answer
chain validator enforces the string. But no self-hosted model server exists
in this deployment: litellm rejects the placeholder with
``LLM Provider NOT provided`` (observed in prod gateway logs, Dec 2026), so
the safety net never worked.

The LLM adapter resolves the placeholder to a routable in-region Bedrock
model at provider-call build time. The deviation — the alias target is
in-region and AWS-managed, not literally self-hosted — is recorded in
``docs/plans/phase1/phase1_as_built_deviations.md``.
"""

from __future__ import annotations

# Configured placeholder -> routable model actually called. The target is
# approved and priced (config/prices.yaml), active on Bedrock, and distinct
# within the prod primary chain (verified by
# test_prod_chain_placeholders_resolve_to_routable_models). The earlier
# candidate ``bedrock/anthropic.claude-3-5-haiku-20241022-v1:0`` is retired by
# AWS (prod call: "model version has reached the end of its life", Dec 2026).
# The cheap chain knowingly aliases to its own fallback 1: no fourth approved
# active chat model exists (see phase1_as_built_deviations.md).
SELF_HOSTED_ALIASES: dict[str, str] = {
    'self_hosted/open_model_small': 'bedrock/us.anthropic.claude-haiku-4-5-20251001-v1:0',
}


def resolve_model_alias(model_id: str) -> str:
    """Return the routable model id for a configured placeholder.

    Unknown and non-placeholder ids pass through unchanged.
    """
    return SELF_HOSTED_ALIASES.get(model_id, model_id)
