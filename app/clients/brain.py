import json
import re
from datetime import datetime
from html import unescape
import unicodedata
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.clients.base import BaseSourceClient
from app.models.source import BrainCommentSourceModel


class BrainClient(BaseSourceClient):
    _UK_MONTHS = {
        "січня": 1,
        "лютого": 2,
        "березня": 3,
        "квітня": 4,
        "травня": 5,
        "червня": 6,
        "липня": 7,
        "серпня": 8,
        "вересня": 9,
        "жовтня": 10,
        "листопада": 11,
        "грудня": 12,
    }

    async def fetch_comments(self, url: str) -> list[BrainCommentSourceModel]:
        html = await self._fetch_text(url)

        comments = await self._fetch_via_api(url, html)
        if comments:
            return comments

        rendered = await self._fetch_rendered_html(url)
        if rendered:
            comments = await self._fetch_via_api(url, rendered)
            if comments:
                return comments
            comments = self._parse_comments_from_html(rendered)
            if comments:
                return comments

        return self._parse_comments_from_html(html)

    async def _fetch_via_api(self, url: str, html: str) -> list[BrainCommentSourceModel]:
        product_id = self._extract_product_id(url, html)
        if not product_id:
            return []

        api_candidates = [
            f"https://brain.com.ua/api/reviews/{product_id}",
            f"https://brain.com.ua/reviews/{product_id}.json",
        ]

        for api_url in api_candidates:
            try:
                payload = await self._fetch_json(api_url)
            except Exception:
                continue
            comments = self._parse_api_payload(payload)
            if comments:
                return self._dedupe_comments(comments)

        return []

    def _extract_product_id(self, url: str, html: str) -> str | None:
        match = re.search(r"(\d+)(?:\.html)?$", urlsplit(url).path)
        if match:
            return match.group(1)

        html_match = re.search(r'"product_id"\s*:\s*"?(\d+)"?', html)
        if html_match:
            return html_match.group(1)
        return None

    def _parse_api_payload(self, payload: dict | list) -> list[BrainCommentSourceModel]:
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            items = payload.get("reviews", payload.get("data", []))
        else:
            items = []

        result: list[BrainCommentSourceModel] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            result.append(
                BrainCommentSourceModel(
                    rating=item.get("rating"),
                    advantages_html=item.get("advantages"),
                    shortcomings_html=item.get("shortcomings"),
                    comment_html=item.get("comment") or item.get("text"),
                    date=item.get("created_at") or item.get("date"),
                )
            )
        return result

    def _parse_comments_from_html(self, html: str) -> list[BrainCommentSourceModel]:
        soup = BeautifulSoup(html, "lxml")
        result: list[BrainCommentSourceModel] = []

        for script in soup.select('script[type="application/ld+json"]'):
            try:
                payload = json.loads(script.get_text(strip=True), strict=False)
            except json.JSONDecodeError:
                continue

            reviews = payload.get("review") if isinstance(payload, dict) else None
            if isinstance(reviews, dict):
                reviews = [reviews]
            if not isinstance(reviews, list):
                continue

            for review in reviews:
                result.append(
                    BrainCommentSourceModel(
                        rating=(review.get("reviewRating") or {}).get("ratingValue"),
                        advantages_html=review.get("positiveNotes"),
                        shortcomings_html=review.get("negativeNotes"),
                        comment_html=review.get("reviewBody"),
                        date=review.get("datePublished"),
                    )
                )

        result.extend(self._parse_comments_from_brain_blocks(soup))
        return self._dedupe_comments(result)

    def _parse_comments_from_brain_blocks(self, soup: BeautifulSoup) -> list[BrainCommentSourceModel]:
        comments: list[BrainCommentSourceModel] = []

        for node in soup.select(".br-pt-bc-item.deep-1"):
            cid = (node.get("data-cid") or "").strip()
            rating_raw = (node.select_one(".br-pt-bc-rating") or {}).get("data-comment-mark")
            text_node = node.select_one(".br-comment-text")
            date_text = self._strip_html(str(node.select_one(".br-pt-bc-date") or ""))
            normalized_date = self._normalize_brain_date_text(date_text)

            comment_text = self._strip_html(str(text_node or ""))
            if not comment_text:
                continue

            comment_with_cid = f"{comment_text}\n<!--cid:{cid}-->" if cid else comment_text

            rating_value = None
            if rating_raw:
                try:
                    rating_value = float(rating_raw)
                except ValueError:
                    rating_value = None

            comments.append(
                BrainCommentSourceModel(
                    rating=rating_value,
                    advantages_html=None,
                    shortcomings_html=None,
                    comment_html=comment_with_cid,
                    date=normalized_date,
                )
            )

        return comments

    @staticmethod
    def _dedupe_comments(items: list[BrainCommentSourceModel]) -> list[BrainCommentSourceModel]:
        deduped: list[BrainCommentSourceModel] = []
        index_by_text: dict[str, int] = {}

        for item in items:
            raw_text = (item.comment_html or "").strip()
            if not raw_text:
                continue

            clean_text = re.sub(r"\s*<!--cid:\d+-->\s*$", "", raw_text).strip()
            norm_text = BrainClient._normalize_comment_dedupe_key(clean_text)
            if not norm_text:
                continue

            item.comment_html = clean_text
            existing_index = index_by_text.get(norm_text)
            if existing_index is None:
                index_by_text[norm_text] = len(deduped)
                deduped.append(item)
                continue

            existing = deduped[existing_index]

            # Merge duplicate entries and keep richer data.
            existing.rating = existing.rating if existing.rating is not None else item.rating
            existing.advantages_html = existing.advantages_html or item.advantages_html
            existing.shortcomings_html = existing.shortcomings_html or item.shortcomings_html

            existing_has_date = BrainClient._is_parseable_date(existing.created_at)
            item_has_date = BrainClient._is_parseable_date(item.created_at)
            if item_has_date and not existing_has_date:
                existing.created_at = item.created_at

        return deduped

    @staticmethod
    def _normalize_comment_dedupe_key(value: str) -> str:
        text = unescape(value)
        text = unicodedata.normalize("NFKC", text)
        text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
        text = text.translate(str.maketrans({
            "’": "'",
            "‘": "'",
            "`": "'",
            "´": "'",
            "ʼ": "'",
            "՚": "'",
            "“": '"',
            "”": '"',
        }))
        text = re.sub(r"\s+", " ", text).strip().lower()
        return text

    @classmethod
    def _normalize_brain_date_text(cls, value: str | None) -> str | None:
        if not value:
            return None
        text = " ".join(value.strip().lower().replace(",", " ").split())

        # dd.mm.yyyy
        numeric = re.search(r"(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})", text)
        if numeric:
            day, month, year = (int(numeric.group(1)), int(numeric.group(2)), int(numeric.group(3)))
            return f"{year:04d}-{month:02d}-{day:02d}"

        # dd <ukrainian month> yyyy (e.g. 08 березня 2026)
        local = re.search(r"(\d{1,2})\s+([a-zа-щьюяіїєґ]+)\s+(\d{4})", text)
        if local:
            day = int(local.group(1))
            month_name = local.group(2)
            year = int(local.group(3))
            month = cls._UK_MONTHS.get(month_name)
            if month:
                return f"{year:04d}-{month:02d}-{day:02d}"

        # Already ISO-like
        iso = text.replace("z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso)
            return dt.isoformat()
        except ValueError:
            return None

    @staticmethod
    def _is_parseable_date(value: str | datetime | None) -> bool:
        if value is None:
            return False
        if isinstance(value, datetime):
            return True
        iso = value.strip().replace("Z", "+00:00")
        try:
            datetime.fromisoformat(iso)
            return True
        except ValueError:
            return False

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
