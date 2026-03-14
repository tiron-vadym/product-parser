import json
import re
from collections import deque
from urllib.parse import urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from app.clients.base import BaseSourceClient
from app.core.exceptions import ParseDataError, UpstreamHTTPError, UpstreamTimeoutError
from app.models.source import ComfyCommentSourceModel


class ComfyClient(BaseSourceClient):
    _BROWSER_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/123.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "uk-UA,uk;q=0.9,ru;q=0.8,en;q=0.7",
        "Referer": "https://www.google.com/",
    }

    async def fetch_comments(self, url: str, sku: str | None = None) -> list[ComfyCommentSourceModel]:
        if sku:
            comments = await self._fetch_reviews_showcase_by_sku(sku)
            if comments:
                return comments

        html = await self._fetch_text(url)
        html_candidates = [html]

        if self._looks_like_antibot_page(html):
            try:
                html_candidates.append(await self._fetch_text_with_browser_headers(url, fallback=html))
            except Exception:
                pass
            html_candidates.extend(await self._fetch_alternative_html_variants(url))

        for candidate_html in self._unique_html_candidates(html_candidates):
            comments = await self._fetch_via_api(candidate_html)
            if comments:
                return comments

            comments = self._parse_comments_from_initial_state(candidate_html)
            if comments:
                return comments

            comments = self._parse_comments_from_html(candidate_html)
            if comments:
                return comments

        rendered = await self._fetch_rendered_html(url)
        if rendered:
            comments = await self._fetch_via_api(rendered)
            if comments:
                return comments

            comments = self._parse_comments_from_initial_state(rendered)
            if comments:
                return comments

            comments = self._parse_comments_from_html(rendered)
            if comments:
                return comments

        return []

    async def _fetch_reviews_showcase_by_sku(self, sku: str) -> list[ComfyCommentSourceModel]:
        sku = (sku or "").strip()
        if not sku:
            return []

        url = f"https://comfy.ua/api/reviews/v2/sc?sku={sku}"
        try:
            response = await self.http_client.get(url, headers=self._BROWSER_HEADERS)
            response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException as exc:
            raise UpstreamTimeoutError(str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            raise UpstreamHTTPError(exc.response.status_code, str(exc)) from exc
        except ValueError as exc:
            raise ParseDataError(str(exc)) from exc

        return self._parse_api_payload(payload)

    async def _fetch_via_api(self, html: str) -> list[ComfyCommentSourceModel]:
        product_id = self._extract_product_id(html)
        if not product_id:
            return []

        api_candidates = [
            f"https://comfy.ua/api/review/list?productId={product_id}",
            f"https://comfy.ua/reviews/product/{product_id}",
        ]

        for api_url in api_candidates:
            try:
                payload = await self._fetch_json(api_url)
            except Exception:
                continue
            comments = self._parse_api_payload(payload)
            if comments:
                return comments
        return []

    def _extract_product_id(self, html: str) -> str | None:
        soup = BeautifulSoup(html, "lxml")
        node = soup.select_one("[data-product-id]")
        if node:
            return node.get("data-product-id")

        patterns = [
            r'"productId"\s*:\s*"?(\d+)"?',
            r'"product_id"\s*:\s*"?(\d+)"?',
            r'"product"\s*:\s*\{[^{}]*"id"\s*:\s*"?(\d+)"?',
        ]
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                return match.group(1)
        return None

    def _parse_api_payload(self, payload: dict | list) -> list[ComfyCommentSourceModel]:
        items = self._extract_review_items(payload)
        result: list[ComfyCommentSourceModel] = []

        for item in items:
            if not isinstance(item, dict):
                continue

            rating = item.get("rating") or item.get("rate") or item.get("score") or item.get("productRating")
            if rating is None and isinstance(item.get("reviewRating"), dict):
                rating = item["reviewRating"].get("ratingValue")
            if isinstance(rating, (int, float)) and rating > 5:
                rating = round(float(rating) / 20, 2)

            pros = (
                item.get("advantages")
                or item.get("pros")
                or item.get("pluses")
                or item.get("positiveNotes")
                or item.get("positive_notes")
            )
            cons = (
                item.get("shortcomings")
                or item.get("cons")
                or item.get("minuses")
                or item.get("negativeNotes")
                or item.get("negative_notes")
                or item.get("disadvantages")
            )
            comment = (
                item.get("comment")
                or item.get("text")
                or item.get("review")
                or item.get("reviewBody")
                or item.get("body")
                or item.get("content")
                or item.get("detail")
            )
            created_at = (
                item.get("created_at")
                or item.get("createdAt")
                or item.get("date")
                or item.get("created")
                or item.get("datePublished")
            )

            if all(value in (None, "") for value in (rating, pros, cons, comment, created_at)):
                continue

            result.append(
                ComfyCommentSourceModel(
                    rating=rating,
                    pros_html=pros,
                    cons_html=cons,
                    comment_html=comment,
                    created_at=created_at,
                )
            )

        return result

    def _extract_review_items(self, payload: dict | list) -> list:
        if isinstance(payload, list):
            return payload

        if not isinstance(payload, dict):
            return []

        review_keys = {
            "rating",
            "rate",
            "score",
            "productRating",
            "comment",
            "text",
            "review",
            "reviewBody",
            "detail",
            "advantages",
            "disadvantages",
            "shortcomings",
            "pros",
            "cons",
            "pluses",
            "minuses",
        }

        def looks_like_review(item: object) -> bool:
            return isinstance(item, dict) and bool(review_keys.intersection(item.keys()))

        queue: deque[dict | list] = deque([payload])
        while queue:
            current = queue.popleft()

            if isinstance(current, list):
                if current and any(looks_like_review(item) for item in current):
                    return current
                for item in current:
                    if isinstance(item, (dict, list)):
                        queue.append(item)
                continue

            for key in ("reviews", "items", "comments", "data", "result", "payload", "list", "rows"):
                value = current.get(key)
                if isinstance(value, list) and value:
                    if any(looks_like_review(item) for item in value):
                        return value
                    queue.append(value)
                elif isinstance(value, dict):
                    queue.append(value)

            for value in current.values():
                if isinstance(value, (dict, list)):
                    queue.append(value)

        return []

    def _parse_comments_from_html(self, html: str) -> list[ComfyCommentSourceModel]:
        soup = BeautifulSoup(html, "lxml")
        result: list[ComfyCommentSourceModel] = []

        for script in soup.select('script[type="application/ld+json"]'):
            try:
                payload = json.loads(script.get_text(strip=True))
            except json.JSONDecodeError:
                continue

            reviews = payload.get("review") if isinstance(payload, dict) else None
            if isinstance(reviews, dict):
                reviews = [reviews]
            if not isinstance(reviews, list):
                continue

            for review in reviews:
                result.append(
                    ComfyCommentSourceModel(
                        rating=(review.get("reviewRating") or {}).get("ratingValue"),
                        pros_html=review.get("positiveNotes"),
                        cons_html=review.get("negativeNotes"),
                        comment_html=review.get("reviewBody"),
                        created_at=review.get("datePublished"),
                    )
                )

        if result:
            return result

        for node in soup.select(".review-item, [data-qa='review-item']"):
            rating = node.get("data-rating")
            pros = self._strip_html(str(node.select_one(".review-advantages, .pros") or ""))
            cons = self._strip_html(str(node.select_one(".review-shortcomings, .cons") or ""))
            text = self._strip_html(str(node.select_one(".review-text, .text") or ""))
            date_text = (node.select_one("time") or {}).get("datetime") if node.select_one("time") else None

            result.append(
                ComfyCommentSourceModel(
                    rating=float(rating) if rating else None,
                    pros_html=pros,
                    cons_html=cons,
                    comment_html=text,
                    created_at=date_text,
                )
            )

        return result

    async def _fetch_rendered_html(self, url: str) -> str | None:
        try:
            from playwright.async_api import async_playwright
        except Exception:
            return None

        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.goto(url, wait_until="networkidle", timeout=15000)
                content = await page.content()
                await browser.close()
                return content
        except Exception:
            return None

    @staticmethod
    def _looks_like_antibot_page(html: str) -> bool:
        lower = html.lower()
        return "_incapsula_resource" in lower or "id=\"main-iframe\"" in lower

    async def _fetch_text_with_browser_headers(self, url: str, fallback: str = "") -> str:
        try:
            response = await self.http_client.get(url, headers=self._BROWSER_HEADERS)
            response.raise_for_status()
            return response.text or fallback
        except httpx.TimeoutException as exc:
            raise UpstreamTimeoutError(str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            raise UpstreamHTTPError(exc.response.status_code, str(exc)) from exc

    def _parse_comments_from_initial_state(self, html: str) -> list[ComfyCommentSourceModel]:
        state = self._extract_initial_state_payload(html)
        if not isinstance(state, dict):
            return []

        reviews_payload = state.get("reviews")
        comments = self._parse_api_payload(reviews_payload)
        if comments:
            return comments

        product_payload = state.get("product")
        comments = self._parse_api_payload(product_payload)
        if comments:
            return comments

        return []

    @staticmethod
    def _extract_initial_state_payload(html: str) -> dict | list | None:
        marker = "window.__INITIAL_STATE__="
        start = html.find(marker)
        if start == -1:
            return None

        idx = start + len(marker)
        if idx >= len(html):
            return None
        if html[idx] not in "[{":
            return None

        opening = html[idx]
        closing = "}" if opening == "{" else "]"
        depth = 0
        in_string = False
        escaped = False

        for pos in range(idx, len(html)):
            ch = html[pos]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
                continue

            if ch == opening:
                depth += 1
            elif ch == closing:
                depth -= 1
                if depth == 0:
                    raw = html[idx : pos + 1]
                    try:
                        return json.loads(raw)
                    except json.JSONDecodeError:
                        return None

        return None

    @staticmethod
    def _unique_html_candidates(items: list[str]) -> list[str]:
        unique: list[str] = []
        seen: set[str] = set()
        for value in items:
            if not value:
                continue
            marker = f"{len(value)}:{hash(value)}"
            if marker in seen:
                continue
            seen.add(marker)
            unique.append(value)
        return unique

    async def _fetch_alternative_html_variants(self, url: str) -> list[str]:
        html_variants: list[str] = []
        for candidate_url in self._build_alternative_urls(url):
            try:
                html = await self._fetch_text_with_browser_headers(candidate_url)
            except Exception:
                continue
            html_variants.append(html)
            if not self._looks_like_antibot_page(html) and "window.__INITIAL_STATE__=" in html:
                break
        return html_variants

    @staticmethod
    def _build_alternative_urls(url: str) -> list[str]:
        parsed = urlsplit(url)
        path_parts = [part for part in parsed.path.split("/") if part]

        if path_parts and path_parts[0].lower() in {"ua", "ru", "uk", "en"}:
            base_parts = path_parts[1:]
        else:
            base_parts = path_parts

        base_path = "/" + "/".join(base_parts) if base_parts else ""
        ua_path = "/" + "/".join(["ua", *base_parts]) if base_parts else "/ua"

        candidates = [
            urlunsplit(("https", "comfy.ua", base_path, "", "")),
            urlunsplit(("https", "www.comfy.ua", base_path, "", "")),
            urlunsplit(("https", "comfy.ua", ua_path, "", "")),
            urlunsplit(("https", "www.comfy.ua", ua_path, "", "")),
        ]

        result: list[str] = []
        seen: set[str] = set()
        current = urlunsplit((parsed.scheme.lower() or "https", parsed.netloc.lower(), parsed.path, "", ""))
        for candidate in candidates:
            if candidate == current:
                continue
            if candidate in seen:
                continue
            seen.add(candidate)
            result.append(candidate)
        return result
