from datetime import datetime

from pydantic import BaseModel


class OfferInternalModel(BaseModel):
    url: str | None = None
    original_url: str | None = None
    title: str | None = None
    shop: str | None = None
    price: float | None = None
    is_used: bool | None = None


class CommentInternalModel(BaseModel):
    rating: float | None = None
    advantages: str = ""
    shortcomings: str = ""
    comment: str = ""
    created_at: datetime | None = None
