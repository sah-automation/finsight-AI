from pydantic import Field

from .strict_base_model import (
    StrictBaseModel,
)


class AccessConfig(StrictBaseModel):
    roles: list[str] = Field(
        default_factory=lambda: [
            'executive_leadership',
            'corporate_finance_planners',
            'audit_compliance',
            'company_admin',
        ]
    )
    permissions_file: str = 'config/permissions.yaml'
    role_cache_seconds_privileged: int = Field(ge=0, default=0)
    users_per_company_max: int = Field(ge=1, default=10)
    seat_limit: int = Field(ge=1, default=10)
    role_limits: dict[str, int] = Field(
        default_factory=lambda: {
            'executive_leadership': 3,
            'corporate_finance_planners': 4,
            'audit_compliance': 2,
            'company_admin': 1,
        }
    )
