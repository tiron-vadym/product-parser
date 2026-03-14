from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import HttpUrl

from app.api.dependencies import get_comment_service, get_offer_service, verify_api_key
from app.models.api import CommentsResponseModel, OffersResponseModel, PriceSortType
from app.services.product_service import CommentService, OfferService

router = APIRouter(prefix="/product", tags=["product"])


@router.get("/offers", response_model=OffersResponseModel)
async def get_product_offers(
    url: HttpUrl,
    timeout_limit: Annotated[float | None, Query(ge=0.1, le=120)] = None,
    count_limit: Annotated[int | None, Query(ge=1, le=500)] = None,
    price_sort: PriceSortType | None = None,
    _: None = Depends(verify_api_key),
    service: OfferService = Depends(get_offer_service),
) -> OffersResponseModel:
    clean_url, offers = await service.get_offers(
        url=str(url),
        timeout_limit=timeout_limit,
        count_limit=count_limit,
        price_sort=price_sort,
    )
    return OffersResponseModel(url=clean_url, offers=offers)


@router.get("/comments", response_model=CommentsResponseModel)
async def get_product_comments(
    url: HttpUrl,
    date_to: date | None = None,
    comfy_sku: Annotated[str | None, Query(min_length=3, max_length=64)] = None,
    _: None = Depends(verify_api_key),
    service: CommentService = Depends(get_comment_service),
) -> CommentsResponseModel:
    clean_url, comments = await service.get_comments(url=str(url), date_to=date_to, comfy_sku=comfy_sku)
    return CommentsResponseModel(url=clean_url, comments=comments)
