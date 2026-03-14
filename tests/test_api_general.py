from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import register_exception_handlers
from app.api.routes.product import router as product_router
from app.core.config import get_settings
from app.core.exceptions import UpstreamHTTPError
from app.models.source import BrainCommentSourceModel, ComfyCommentSourceModel, HotlineOfferSourceModel
from app.services.product_service import CommentService, OfferService


class _RepoStub:
    async def save_comments(self, url: str, comments: list[dict]) -> None:
        return None

    async def save_offers(self, url: str, offers: list[dict]) -> None:
        return None


class _ComfyClientStub:
    async def fetch_comments(self, url: str, sku: str | None = None):
        return [
            ComfyCommentSourceModel(
                rating=5,
                pros_html="<b>Fast</b>",
                cons_html="",
                comment_html="<p>Great phone</p>",
                created_at="2026-03-10T10:00:00Z",
            )
        ]


class _BrainClientStub:
    async def fetch_comments(self, url: str):
        return [
            BrainCommentSourceModel(
                rating=4,
                advantages_html="Good battery",
                shortcomings_html="",
                comment_html="Works stable",
                date="2026-02-14T00:00:00Z",
            )
        ]


class _HotlineClientStub:
    async def fetch_offers(self, url: str):
        return [
            HotlineOfferSourceModel(price=300, condition="new", title="B"),
            HotlineOfferSourceModel(price=100, condition="used", title="A"),
            HotlineOfferSourceModel(price=200, condition="new", title="C"),
        ]


class _HotlineErrorClientStub:
    async def fetch_offers(self, url: str):
        raise UpstreamHTTPError(503, "Upstream unavailable")


def _build_test_client(*, hotline_client=None) -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(product_router)

    repo = _RepoStub()
    comment_service = CommentService(
        comfy_client=cast(Any, _ComfyClientStub()),
        brain_client=cast(Any, _BrainClientStub()),
        repository=cast(Any, repo),
    )
    offer_service = OfferService(
        hotline_client=cast(Any, hotline_client or _HotlineClientStub()),
        repository=cast(Any, repo),
    )

    app_any = cast(Any, app)
    app_any.state.comment_service = comment_service
    app_any.state.offer_service = offer_service

    return TestClient(app)


def test_comments_endpoint_comfy_flow_returns_normalized_url_and_comments() -> None:
    client = _build_test_client()

    response = client.get(
        "/product/comments",
        params={"url": "https://Comfy.ua/ua/product/test-phone/?ref=1#x"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["url"] == "https://comfy.ua/product/test-phone"
    assert len(payload["comments"]) == 1
    assert payload["comments"][0]["comment"] == "Great phone"
    assert payload["comments"][0]["advantages"] == "Fast"


def test_comments_endpoint_unsupported_source_returns_422() -> None:
    client = _build_test_client()

    response = client.get(
        "/product/comments",
        params={"url": "https://example.com/product/123"},
    )

    assert response.status_code == 422
    assert "Unsupported source URL" in response.json()["detail"]


def test_offers_endpoint_applies_sort_and_limit() -> None:
    client = _build_test_client()

    response = client.get(
        "/product/offers",
        params={
            "url": "https://hotline.ua/ua/test-product/",
            "price_sort": "asc",
            "count_limit": 2,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["url"] == "https://hotline.ua/test-product"
    assert len(payload["offers"]) == 2
    assert payload["offers"][0]["price"] == 100
    assert payload["offers"][0]["is_used"] is True


def test_offers_endpoint_maps_upstream_5xx_to_502() -> None:
    client = _build_test_client(hotline_client=_HotlineErrorClientStub())

    response = client.get(
        "/product/offers",
        params={"url": "https://hotline.ua/test-product"},
    )

    assert response.status_code == 502
    assert "Upstream unavailable" in response.json()["detail"]


def test_api_key_required_returns_401_when_key_is_configured(monkeypatch) -> None:
    monkeypatch.setenv("API_KEY", "secret-key")
    get_settings.cache_clear()

    client = _build_test_client()
    response = client.get(
        "/product/comments",
        params={"url": "https://brain.com.ua/ukr/item-p1.html"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "API key required"

    monkeypatch.delenv("API_KEY", raising=False)
    get_settings.cache_clear()
