from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Offer(BaseModel):
    """Normalized single-item marketplace offer for recommendation cards."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source: Literal["vinted", "ebay"] = "vinted"
    title: str = Field(min_length=1)
    description: str | None = None
    brand: str | None = None
    category: str | None = None
    attributes: dict[str, str] = Field(default_factory=dict)
    price_amount: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    buyer_total_amount: Decimal | None = Field(default=None, gt=0)
    image_urls: list[HttpUrl] = Field(min_length=1)
    offer_url: HttpUrl
    availability: Literal["listed", "unknown"] = "unknown"
    variant_id: str | None = None
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

