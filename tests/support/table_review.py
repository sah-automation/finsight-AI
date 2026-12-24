"""Shared config-driven table review policy for tests (item 7)."""

from __future__ import annotations

from finsight.core.config import load_config, reset_config
from finsight.domain.services.table_review_policy import TableReviewPolicy


def review_policy() -> TableReviewPolicy:
    """Return the policy built from the committed ``config/schema.yaml``."""
    reset_config()
    return TableReviewPolicy.from_config(load_config('test'))
