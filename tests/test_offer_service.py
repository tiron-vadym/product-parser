import pytest

from app.models.source import HotlineOfferSourceModel
from app.services.product_service import OfferService


class FakeHotlineClient:
    async def fetch_offers(self, url: str):
        return [
            HotlineOfferSourceModel(price=300, condition="new", title="B"),
            HotlineOfferSourceModel(price=100, condition="б/у", title="A"),
            HotlineOfferSourceModel(price=200, condition="used", title="C"),
        ]


class FakeRepository:
    async def save_offers(self, url: str, offers: list[dict]) -> None:
        return None


@pytest.mark.asyncio
async def test_offer_service_sort_and_limit() -> None:
    service = OfferService(FakeHotlineClient(), FakeRepository())
    _, offers = await service.get_offers(
        url="https://hotline.ua/ua/test-product/",
        timeout_limit=None,
        count_limit=2,
        price_sort="asc",
    )

    assert len(offers) == 2
    assert offers[0].price == 100
    assert offers[0].is_used is True
