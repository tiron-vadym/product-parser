import asyncio
import json
from datetime import date, datetime, time, timezone
from urllib.parse import urlsplit

from app.clients.brain import BrainClient
from app.clients.comfy import ComfyClient
from app.clients.hotline import HotlineClient
from app.core.config import get_settings
from app.core.exceptions import SourceNotSupportedError
from app.core.url_utils import UrlNormalizer
from app.models.api import CommentAPIModel, OfferAPIModel, PriceSortType
from app.models.internal import CommentInternalModel, OfferInternalModel
from app.models.source import BrainCommentSourceModel, ComfyCommentSourceModel, HotlineOfferSourceModel
from app.repositories.product_repository import ProductRepository


class OfferService:
    def __init__(self, hotline_client: HotlineClient, repository: ProductRepository):
        self._hotline_client = hotline_client
        self._repository = repository

    async def get_offers(
        self,
        url: str,
        timeout_limit: float | None,
        count_limit: int | None,
        price_sort: PriceSortType | None,
    ) -> tuple[str, list[OfferAPIModel]]:
        clean_url = UrlNormalizer.normalize(url)

        offers_source = await self._fetch_with_timeout(clean_url, timeout_limit)
        internal = [self._map_hotline_offer(item) for item in offers_source]

        if price_sort:
            reverse = price_sort == "desc"
            internal.sort(key=lambda i: (i.price is None, i.price if i.price is not None else 0), reverse=reverse)

        if count_limit is not None:
            internal = internal[:count_limit]

        response = [OfferAPIModel(**item.model_dump()) for item in internal]
        await self._repository.save_offers(clean_url, [item.model_dump(mode="json") for item in response])

        return clean_url, response

    async def _fetch_with_timeout(self, url: str, timeout_limit: float | None) -> list[HotlineOfferSourceModel]:
        if timeout_limit is None:
            return await self._hotline_client.fetch_offers(url)

        try:
            return await asyncio.wait_for(self._hotline_client.fetch_offers(url), timeout=timeout_limit)
        except asyncio.TimeoutError:
            return []

    @staticmethod
    def _map_hotline_offer(source: HotlineOfferSourceModel) -> OfferInternalModel:
        condition = (source.condition or "").lower()
        is_used = any(token in condition for token in ("б/в", "б/у", "used", "вжив"))
        return OfferInternalModel(
            url=source.deeplink,
            original_url=source.original_url,
            title=source.title,
            shop=source.shop_name,
            price=source.price,
            is_used=is_used,
        )


class CommentService:
    def __init__(self, comfy_client: ComfyClient, brain_client: BrainClient, repository: ProductRepository):
        self._comfy_client = comfy_client
        self._brain_client = brain_client
        self._repository = repository
        self._comfy_sku_map = self._build_comfy_sku_map()

    async def get_comments(self, url: str, date_to: date | None, comfy_sku: str | None = None) -> tuple[str, list[CommentAPIModel]]:
        clean_url = UrlNormalizer.normalize(url)
        source_name = self._detect_source(clean_url)

        if source_name == "comfy":
            resolved_sku = self._resolve_comfy_sku(clean_url, comfy_sku)
            comments = await self._comfy_client.fetch_comments(clean_url, sku=resolved_sku)
            internal = [self._map_comfy_comment(item) for item in comments]
        else:
            comments = await self._brain_client.fetch_comments(clean_url)
            internal = [self._map_brain_comment(item) for item in comments]

        if date_to:
            end_dt = datetime.combine(date_to, time.max).replace(tzinfo=timezone.utc)
            internal = [item for item in internal if item.created_at is None or item.created_at <= end_dt]

        response = [CommentAPIModel(**item.model_dump()) for item in internal]
        await self._repository.save_comments(clean_url, [item.model_dump(mode="json") for item in response])

        return clean_url, response

    @staticmethod
    def _detect_source(url: str) -> str:
        host = urlsplit(url).netloc.lower()
        if "comfy.ua" in host:
            return "comfy"
        if "brain.com.ua" in host:
            return "brain"
        raise SourceNotSupportedError(f"Unsupported source URL: {url}")

    @staticmethod
    def _map_comfy_comment(source: ComfyCommentSourceModel) -> CommentInternalModel:
        created_at = CommentService._normalize_datetime(source.created_at)
        return CommentInternalModel(
            rating=float(source.rating) if source.rating is not None else None,
            advantages=CommentService._clean_text(source.pros_html),
            shortcomings=CommentService._clean_text(source.cons_html),
            comment=CommentService._clean_text(source.comment_html),
            created_at=created_at,
        )

    @staticmethod
    def _map_brain_comment(source: BrainCommentSourceModel) -> CommentInternalModel:
        created_at = CommentService._normalize_datetime(source.created_at)
        return CommentInternalModel(
            rating=float(source.rating) if source.rating is not None else None,
            advantages=CommentService._clean_text(source.advantages_html),
            shortcomings=CommentService._clean_text(source.shortcomings_html),
            comment=CommentService._clean_text(source.comment_html),
            created_at=created_at,
        )

    @staticmethod
    def _normalize_datetime(value: str | datetime | None) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        parsed = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(parsed)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    @staticmethod
    def _clean_text(value: str | None) -> str:
        from bs4 import BeautifulSoup

        if not value:
            return ""
        soup = BeautifulSoup(value, "lxml")
        return " ".join(soup.get_text(" ", strip=True).split())

    def _resolve_comfy_sku(self, clean_url: str, comfy_sku: str | None) -> str | None:
        if comfy_sku and comfy_sku.strip():
            return comfy_sku.strip()
        return self._comfy_sku_map.get(clean_url)

    @staticmethod
    def _build_comfy_sku_map() -> dict[str, str]:
        mapping: dict[str, str] = {}
        raw = get_settings().comfy_sku_map_json
        if not raw:
            return mapping
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return mapping

        if isinstance(parsed, dict):
            for key, value in parsed.items():
                if not isinstance(key, str) or not isinstance(value, (str, int, float)):
                    continue
                clean_key = UrlNormalizer.normalize(key)
                clean_value = str(value).strip()
                if clean_key and clean_value:
                    mapping[clean_key] = clean_value

        return mapping

