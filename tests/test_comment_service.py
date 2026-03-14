import os
from typing import Any, cast

import pytest

from app.core.config import get_settings
from app.models.source import ComfyCommentSourceModel
from app.services.product_service import CommentService


class _RepoStub:
    async def save_comments(self, url: str, comments: list[dict]) -> None:
        return None


class _ComfyClientStub:
    def __init__(self):
        self.calls: list[tuple[str, str | None]] = []

    async def fetch_comments(self, url: str, sku: str | None = None):
        self.calls.append((url, sku))
        if sku == "3579740":
            return [ComfyCommentSourceModel(rating=5, comment_html="ok")]
        return []


class _BrainClientStub:
    async def fetch_comments(self, url: str):
        raise AssertionError("Brain client must not be used for comfy URL")


@pytest.mark.asyncio
async def test_comment_service_resolves_comfy_sku_from_env_map() -> None:
    os.environ["COMFY_SKU_MAP_JSON"] = (
        '{"https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html":"3579740"}'
    )
    get_settings.cache_clear()

    comfy = _ComfyClientStub()
    service = CommentService(
        comfy_client=cast(Any, comfy),
        brain_client=cast(Any, _BrainClientStub()),
        repository=cast(Any, _RepoStub()),
    )

    _, comments = await service.get_comments(
        url="https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html",
        date_to=None,
    )

    assert len(comments) == 1
    assert comfy.calls and comfy.calls[0][1] == "3579740"

    os.environ.pop("COMFY_SKU_MAP_JSON", None)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_comment_service_without_env_map_passes_none_sku() -> None:
    os.environ.pop("COMFY_SKU_MAP_JSON", None)
    get_settings.cache_clear()

    comfy = _ComfyClientStub()
    service = CommentService(
        comfy_client=cast(Any, comfy),
        brain_client=cast(Any, _BrainClientStub()),
        repository=cast(Any, _RepoStub()),
    )

    _, comments = await service.get_comments(
        url="https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html",
        date_to=None,
    )

    assert comments == []
    assert comfy.calls and comfy.calls[0][1] is None


@pytest.mark.asyncio
async def test_comment_service_ignores_invalid_env_map_json() -> None:
    os.environ["COMFY_SKU_MAP_JSON"] = "{broken-json"
    get_settings.cache_clear()

    comfy = _ComfyClientStub()
    service = CommentService(
        comfy_client=cast(Any, comfy),
        brain_client=cast(Any, _BrainClientStub()),
        repository=cast(Any, _RepoStub()),
    )

    _, comments = await service.get_comments(
        url="https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html",
        date_to=None,
    )

    assert comments == []
    assert comfy.calls and comfy.calls[0][1] is None

    os.environ.pop("COMFY_SKU_MAP_JSON", None)
    get_settings.cache_clear()
