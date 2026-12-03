from pydantic import Field

from .strict_base_model import StrictBaseModel


class ProfileConfig(StrictBaseModel):
    """Delivery settings for self-scoped profile changes."""

    code_ttl_seconds: int = Field(ge=60, le=3600)
    email_source_address: str
