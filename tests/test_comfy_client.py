import httpx
import pytest

from app.clients.comfy import ComfyClient


class _ComfyForFetchFlowTest(ComfyClient):
    async def _fetch_text(self, url: str) -> str:
        return "<html><body>empty</body></html>"

    async def _fetch_json(self, url: str) -> dict | list:
        raise AssertionError("API should not be called when product id is missing")

    async def _fetch_rendered_html(self, url: str) -> str | None:
        return '''
        <html>
            <head>
                <script type="application/ld+json">
                {
                    "review": {
                        "reviewRating": {"ratingValue": 5},
                        "positiveNotes": "Great battery",
                        "negativeNotes": "High price",
                        "reviewBody": "Excellent",
                        "datePublished": "2026-03-01T10:00:00Z"
                    }
                }
                </script>
            </head>
            <body></body>
        </html>
        '''


class _ComfyAntiBotRetryClient(ComfyClient):
    async def _fetch_text(self, url: str) -> str:
        return '<html><body><iframe id="main-iframe" src="/_Incapsula_Resource"></iframe></body></html>'

    async def _fetch_text_with_browser_headers(self, url: str, fallback: str = "") -> str:
        return '''
        <html>
            <head>
                <script type="application/ld+json">
                {
                    "review": {
                        "reviewRating": {"ratingValue": 4},
                        "reviewBody": "Recovered after antibot"
                    }
                }
                </script>
            </head>
            <body></body>
        </html>
        '''

    async def _fetch_json(self, url: str) -> dict | list:
        return {}

    async def _fetch_rendered_html(self, url: str) -> str | None:
        return None


class _ComfyInitialStateFallbackClient(ComfyClient):
    async def _fetch_text(self, url: str) -> str:
        return '''
        <html>
            <head>
                <script>
                    window.__INITIAL_STATE__={
                        "reviews":{
                            "reviews":[
                                {
                                    "productRating":100,
                                    "detail":"Text from state",
                                    "advantages":"Fast",
                                    "disadvantages":"Price",
                                    "createdAt":"2026-03-10 10:25:47"
                                }
                            ]
                        }
                    };
                </script>
            </head>
            <body></body>
        </html>
        '''

    async def _fetch_json(self, url: str) -> dict | list:
        return {}

    async def _fetch_rendered_html(self, url: str) -> str | None:
        return None


class _ComfyAlternativeUrlFallbackClient(ComfyClient):
    async def _fetch_text(self, url: str) -> str:
        return '<html><body><iframe id="main-iframe" src="/_Incapsula_Resource"></iframe></body></html>'

    async def _fetch_text_with_browser_headers(self, url: str, fallback: str = "") -> str:
        if "www.comfy.ua" in url:
            return '''
            <html>
                <head>
                    <script>
                        window.__INITIAL_STATE__={
                            "reviews":{
                                "reviews":[
                                    {
                                        "productRating":100,
                                        "detail":"Recovered from alternative URL",
                                        "advantages":"Battery",
                                        "disadvantages":"Weight",
                                        "createdAt":"2026-03-10 10:25:47"
                                    }
                                ]
                            }
                        };
                    </script>
                </head>
                <body></body>
            </html>
            '''
        return '<html><body><iframe id="main-iframe" src="/_Incapsula_Resource"></iframe></body></html>'

    async def _fetch_json(self, url: str) -> dict | list:
        return {}

    async def _fetch_rendered_html(self, url: str) -> str | None:
        return None


class _ComfySkuOverrideClient(ComfyClient):
    async def _fetch_reviews_showcase_by_sku(self, sku: str):
        assert sku == "3579740"
        return [
            self._build_comment()
        ]

    async def _fetch_text(self, url: str) -> str:
        raise AssertionError("HTML fetch should not be used when sku override works")

    @staticmethod
    def _build_comment():
        from app.models.source import ComfyCommentSourceModel

        return ComfyCommentSourceModel(rating=5, comment_html="From SKU API")


@pytest.mark.asyncio
async def test_fetch_comments_falls_back_to_rendered_html_parsing() -> None:
    client = _ComfyForFetchFlowTest(http_client=httpx.AsyncClient())

    comments = await client.fetch_comments("https://comfy.ua/test-product.html")

    assert len(comments) == 1
    assert comments[0].rating == 5
    assert comments[0].comment_html == "Excellent"


@pytest.mark.asyncio
async def test_fetch_comments_retries_with_browser_headers_on_antibot() -> None:
    client = _ComfyAntiBotRetryClient(http_client=httpx.AsyncClient())

    comments = await client.fetch_comments("https://comfy.ua/test-product.html")

    assert len(comments) == 1
    assert comments[0].rating == 4
    assert comments[0].comment_html == "Recovered after antibot"


@pytest.mark.asyncio
async def test_fetch_comments_parses_reviews_from_initial_state_when_api_empty() -> None:
    client = _ComfyInitialStateFallbackClient(http_client=httpx.AsyncClient())

    comments = await client.fetch_comments("https://comfy.ua/test-product.html")

    assert len(comments) == 1
    assert comments[0].rating == 5
    assert comments[0].pros_html == "Fast"
    assert comments[0].cons_html == "Price"
    assert comments[0].comment_html == "Text from state"


@pytest.mark.asyncio
async def test_fetch_comments_tries_alternative_urls_when_antibot_persists() -> None:
    client = _ComfyAlternativeUrlFallbackClient(http_client=httpx.AsyncClient())

    comments = await client.fetch_comments("https://comfy.ua/test-product.html")

    assert len(comments) == 1
    assert comments[0].rating == 5
    assert comments[0].comment_html == "Recovered from alternative URL"


@pytest.mark.asyncio
async def test_fetch_comments_uses_sku_override_path() -> None:
    client = _ComfySkuOverrideClient(http_client=httpx.AsyncClient())

    comments = await client.fetch_comments("https://comfy.ua/test-product.html", sku="3579740")

    assert len(comments) == 1
    assert comments[0].comment_html == "From SKU API"


def test_parse_api_payload_from_nested_data_items() -> None:
    client = ComfyClient(http_client=httpx.AsyncClient())

    payload = {
        "status": "ok",
        "data": {
            "items": [
                {
                    "rate": 4,
                    "pluses": "Display",
                    "minuses": "No charger",
                    "content": "Good phone",
                    "createdAt": "2026-03-02T11:30:00Z",
                }
            ]
        },
    }

    comments = client._parse_api_payload(payload)

    assert len(comments) == 1
    assert comments[0].rating == 4
    assert comments[0].pros_html == "Display"
    assert comments[0].cons_html == "No charger"
    assert comments[0].comment_html == "Good phone"


def test_parse_api_payload_handles_comfy_review_fields() -> None:
    client = ComfyClient(http_client=httpx.AsyncClient())

    payload = {
        "reviews": [
            {
                "productRating": 80,
                "advantages": "Battery",
                "disadvantages": "Weight",
                "detail": "Good overall",
                "createdAt": "2026-03-02 11:30:00",
            }
        ]
    }

    comments = client._parse_api_payload(payload)

    assert len(comments) == 1
    assert comments[0].rating == 4
    assert comments[0].pros_html == "Battery"
    assert comments[0].cons_html == "Weight"
    assert comments[0].comment_html == "Good overall"


def test_extract_product_id_from_product_object() -> None:
    client = ComfyClient(http_client=httpx.AsyncClient())

    html = '<script>window.__STATE__ = {"product":{"id":987654}};</script>'

    assert client._extract_product_id(html) == "987654"
