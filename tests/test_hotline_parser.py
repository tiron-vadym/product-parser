from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from app.clients.hotline import HotlineClient
from app.models.source import HotlineOfferSourceModel


class _FakeResponse:
    def __init__(self, url: str):
        self.url = url


class _FakeHttpClient:
    def __init__(self, final_url: str):
        self.final_url = final_url

    async def get(self, url: str, follow_redirects: bool = False):
        return _FakeResponse(self.final_url)


class _FailIfCalledHttpClient:
    async def get(self, url: str, follow_redirects: bool = False):
        raise AssertionError("HTTP client should not be called")


def test_parse_offers_from_nuxt_sample_html() -> None:
    sample_path = Path(__file__).resolve().parents[1] / "sample.html"
    html = sample_path.read_text(encoding="utf-8")

    client = HotlineClient(http_client=httpx.AsyncClient())
    offers = client._parse_offers_from_nuxt_json(html)

    assert offers, "Expected at least one offer parsed from sample.html"
    assert all(o.deeplink and "/go/price/" in o.deeplink for o in offers)
    assert all(o.original_url for o in offers)
    assert all(o.title for o in offers)
    assert all(o.shop_name for o in offers)
    assert all(o.condition for o in offers)
    assert any(o.price is not None for o in offers)

    for offer in offers:
        parsed = urlsplit(offer.original_url)
        assert parsed.scheme in {"http", "https"}
        assert parsed.netloc


@pytest.mark.asyncio
async def test_enrich_original_url_from_deeplink_redirect() -> None:
    client = HotlineClient(http_client=_FakeHttpClient("https://elmir.ua/ua/item-123.html?x=1"))
    offers = [
        HotlineOfferSourceModel(
            deeplink="https://hotline.ua/go/price/123/",
            original_url="https://elmir.ua",
            title="t",
            shop_name="s",
            price=1,
            condition="new",
        )
    ]

    enriched = await client._enrich_original_urls(offers)
    assert enriched[0].original_url == "https://elmir.ua/ua/item-123.html?x=1"


@pytest.mark.asyncio
async def test_enrich_does_not_override_full_original_url() -> None:
    client = HotlineClient(http_client=_FailIfCalledHttpClient())
    offers = [
        HotlineOfferSourceModel(
            deeplink="https://hotline.ua/go/price/123/",
            original_url="https://elmir.ua/ua/item-123.html",
            title="t",
            shop_name="s",
            price=1,
            condition="new",
        )
    ]

    enriched = await client._enrich_original_urls(offers)
    assert enriched[0].original_url == "https://elmir.ua/ua/item-123.html"
