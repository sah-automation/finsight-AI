from pydantic import Field, field_validator

from .strict_base_model import (
    StrictBaseModel,
)


class MeteringConfig(StrictBaseModel):
    table_name: str
    flush_interval_seconds: int = Field(ge=1, default=60)
    batch_size: int = Field(ge=1, default=100)
    price_table: str = 'config/prices.yaml'
    shared_cost_split: str = 'requests_and_runtime'
    reconcile_tolerance_percent: int = Field(ge=1, le=25, default=10)
    monthly_budget_usd: str | None = Field(default=None, pattern=r'^\d+(\.\d+)?$')
    billing_export_bucket: str = Field(min_length=1, pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
    billing_export_prefix: str = Field(
        default='billing',
        min_length=1,
        pattern=r'^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$',
    )

    @field_validator('billing_export_bucket', 'billing_export_prefix')
    @classmethod
    def _valid_billing_source(cls, value: str) -> str:
        if value.strip() != value or '..' in value:
            raise ValueError('billing source values must be stripped relative paths')
        return value
