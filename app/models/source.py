from datetime import datetime

from pydantic import BaseModel, Field


class HotlineOfferSourceModel(BaseModel):
    deeplink: str | None = None
    original_url: str | None = None
    title: str | None = None
    shop_name: str | None = None
    price: float | None = None
    condition: str | None = None


class ComfyCommentSourceModel(BaseModel):
    rating: float | None = None
    pros_html: str | None = None
    cons_html: str | None = None
    comment_html: str | None = None
    created_at: datetime | str | None = None


class BrainCommentSourceModel(BaseModel):
    rating: float | None = None
    advantages_html: str | None = None
    shortcomings_html: str | None = None
    comment_html: str | None = None
    created_at: datetime | str | None = Field(default=None, alias="date")
