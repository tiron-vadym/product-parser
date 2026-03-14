from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class OfferAPIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None = None
    original_url: str | None = None
    title: str | None = None
    shop: str | None = None
    price: float | None = None
    is_used: bool | None = None


class OffersResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    offers: list[OfferAPIModel] = Field(default_factory=list)


class CommentAPIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: float | None = None
    advantages: str = ""
    shortcomings: str = ""
    comment: str = ""
    created_at: datetime | None = None


class CommentsResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    comments: list[CommentAPIModel] = Field(default_factory=list)


class PriceSort(str):
    ASC = "asc"
    DESC = "desc"


PriceSortType = Literal["asc", "desc"]
