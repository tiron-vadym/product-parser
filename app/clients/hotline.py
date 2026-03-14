import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from app.clients.base import BaseSourceClient
from app.models.source import HotlineOfferSourceModel


class HotlineClient(BaseSourceClient):
    _BASE_URL = "https://hotline.ua"

    async def fetch_offers(self, url: str) -> list[HotlineOfferSourceModel]:
        html = await self._fetch_text(url)

        offers = self._parse_offers_from_nuxt_json(html)
        if offers:
            return await self._finalize_offers(offers)

        offers = await self._fetch_from_embedded_api(html)
        if offers:
            return await self._finalize_offers(offers)

        offers = self._parse_offers_from_schema_org(html)
        if offers:
            return await self._finalize_offers(offers)

        rendered = await self._fetch_rendered_html(url)
        if rendered:
            offers = self._parse_offers_from_nuxt_json(rendered)
            if offers:
                return await self._finalize_offers(offers)
            offers = await self._fetch_from_embedded_api(rendered)
            if offers:
                return await self._finalize_offers(offers)
            offers = self._parse_offers_from_html(rendered)
            if offers:
                return await self._finalize_offers(offers)

        offers = self._parse_offers_from_html(html)
        return await self._finalize_offers(offers)

    async def _finalize_offers(self, offers: list[HotlineOfferSourceModel]) -> list[HotlineOfferSourceModel]:
        if not offers:
            return []
        enriched = await self._enrich_original_urls(offers)
        return [offer for offer in enriched if offer.deeplink]

    async def _enrich_original_urls(self, offers: list[HotlineOfferSourceModel]) -> list[HotlineOfferSourceModel]:
        for offer in offers:
            if not offer.deeplink:
                continue
            if not self._needs_original_url_enrichment(offer.original_url):
                continue

            resolved = await self._resolve_full_original_url_from_deeplink(offer.deeplink)
            if resolved:
                offer.original_url = resolved
        return offers

    async def _resolve_full_original_url_from_deeplink(self, deeplink: str) -> str | None:
        try:
            response = await self.http_client.get(deeplink, follow_redirects=True)
            final_url = str(response.url)
        except Exception:
            return None

        normalized = self._to_external_url(final_url)
        if not normalized:
            return None

        host = urlsplit(normalized).netloc.lower()
        if "hotline.ua" in host:
            return None
        return normalized

    @staticmethod
    def _needs_original_url_enrichment(url: str | None) -> bool:
        if not url:
            return True
        parsed = urlsplit(url)
        if not parsed.netloc:
            return True
        return parsed.path in ("", "/")

    async def _fetch_from_embedded_api(self, html: str) -> list[HotlineOfferSourceModel]:
        api_url = self._extract_api_url(html)
        if not api_url:
            return []

        data = await self._fetch_json(api_url)
        candidates = data if isinstance(data, list) else data.get("offers", [])

        result: list[HotlineOfferSourceModel] = []
        for item in candidates:
            result.append(
                self._normalize_offer(
                    HotlineOfferSourceModel(
                        deeplink=item.get("url") or item.get("link") or item.get("deeplink"),
                        original_url=item.get("original_url")
                        or item.get("target_url")
                        or item.get("external_url"),
                        title=item.get("title") or item.get("name") or item.get("product_name"),
                        shop_name=item.get("shop") or item.get("shop_name") or item.get("merchant"),
                        price=self._to_price(
                            item.get("price")
                            or item.get("price_value")
                            or item.get("final_price")
                            or item.get("amount")
                        ),
                        condition=item.get("condition") or item.get("state") or item.get("status"),
                    ),
                    html,
                )
            )
        return [offer for offer in result if offer.deeplink]

    def _parse_offers_from_nuxt_json(self, html: str) -> list[HotlineOfferSourceModel]:
        try:
            m = re.search(r"offers:\{edges:\[(.*?)\],currentFilters:", html, flags=re.DOTALL)
            if not m:
                return []

            block = m.group(1)
            aliases = self._extract_nuxt_alias_map(html)
            result: list[HotlineOfferSourceModel] = []

            pos = 0
            while True:
                start = block.find("node:{", pos)
                if start == -1:
                    break

                i = start + len("node:{")
                depth = 1
                while i < len(block) and depth > 0:
                    ch = block[i]
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                    i += 1

                if depth != 0:
                    break

                node_data = block[start + len("node:{") : i - 1]

                conv = self._resolve_nuxt_value(node_data, "conversionUrl", aliases)
                if not conv:
                    pos = i
                    continue

                title = self._resolve_nuxt_value(node_data, "descriptionShort", aliases) or self._resolve_nuxt_value(
                    node_data, "descriptionFull", aliases
                )
                firm = self._resolve_nuxt_value(node_data, "firmTitle", aliases)
                website = self._resolve_nuxt_value(node_data, "website", aliases)
                cond = self._resolve_nuxt_value(node_data, "condition", aliases)
                price_val = self._resolve_nuxt_value(node_data, "price", aliases)

                raw_offer = HotlineOfferSourceModel(
                    deeplink=self._to_absolute_hotline_url(str(conv)),
                    original_url=self._to_external_url(website),
                    title=self._clean_text_value(str(title)) if title is not None else None,
                    shop_name=self._clean_text_value(str(firm)) if firm is not None else None,
                    price=self._to_price(price_val),
                    condition=self._clean_text_value(str(cond)) if cond is not None else None,
                )
                result.append(self._normalize_offer(raw_offer, html))

                pos = i

            return [offer for offer in result if offer.deeplink]
        except Exception:
            return []

    @staticmethod
    def _extract_api_url(html: str) -> str | None:
        matches = re.findall(r"https://[^\"']+offers[^\"']+", html)
        if matches:
            return matches[0]

        script_matches = re.findall(r"window\.__INITIAL_STATE__\s*=\s*({.+?});", html, flags=re.DOTALL)
        for match in script_matches:
            try:
                payload = json.loads(match)
            except json.JSONDecodeError:
                continue
            api_url = payload.get("offersApi") or payload.get("api", {}).get("offers")
            if isinstance(api_url, str):
                return api_url
        return None

    def _parse_offers_from_html(self, html: str) -> list[HotlineOfferSourceModel]:
        soup = BeautifulSoup(html, "lxml")
        offer_nodes = soup.select("[data-qa=\"offers-item\"], .list-item, .offers__item")
        result: list[HotlineOfferSourceModel] = []

        for node in offer_nodes:
            title = self._text(node.select_one("[data-qa=\"offers-item-title\"], .title, .shop-offer__title"))
            shop = self._text(node.select_one("[data-qa=\"shop-name\"], .shop-title, .shop"))
            link = node.select_one("a[href]")
            deeplink = link.get("href") if link else None
            original_url = node.get("data-merchant-url")
            price_text = self._text(node.select_one("[data-qa=\"price\"], .price, .value"))
            condition_text = self._text(node.select_one(".state, .condition, [data-qa=\"condition\"]"))

            result.append(
                self._normalize_offer(
                    HotlineOfferSourceModel(
                        deeplink=deeplink,
                        original_url=original_url,
                        title=title,
                        shop_name=shop,
                        price=self._to_price(price_text),
                        condition=condition_text,
                    ),
                    html,
                )
            )

        return [offer for offer in result if offer.deeplink]

    @staticmethod
    async def _fetch_rendered_html(url: str) -> str | None:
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
    def _text(node) -> str | None:
        if not node:
            return None
        text = " ".join(node.get_text(" ", strip=True).split())
        return text or None

    @staticmethod
    def _to_price(raw: object) -> float | None:
        if raw is None:
            return None
        text = str(raw)
        digits = re.sub(r"[^\d.,]", "", text).replace(",", ".")
        if not digits:
            return None
        try:
            return float(digits)
        except ValueError:
            return None

    def _parse_offers_from_schema_org(self, html: str) -> list[HotlineOfferSourceModel]:
        try:
            json_ld_pattern = r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>'
            matches = re.findall(json_ld_pattern, html, re.DOTALL)

            for match in matches:
                try:
                    data = json.loads(match)

                    if data.get("@type") != "Product":
                        continue

                    offers = data.get("offers", [])
                    if not offers:
                        continue

                    if not isinstance(offers, list):
                        offers = [offers]

                    result: list[HotlineOfferSourceModel] = []
                    for offer in offers:
                        if not isinstance(offer, dict):
                            continue

                        url_val = offer.get("url") or offer.get("itemOffered", {}).get("url")
                        title = data.get("name")
                        price = offer.get("price") or offer.get("priceSpecification", {}).get("price")
                        seller = offer.get("seller", {})
                        shop_name = seller.get("name") if isinstance(seller, dict) else None
                        original_url = offer.get("url")

                        if url_val:
                            result.append(
                                self._normalize_offer(
                                    HotlineOfferSourceModel(
                                        deeplink=url_val,
                                        original_url=original_url,
                                        title=title,
                                        shop_name=shop_name,
                                        price=self._to_price(price),
                                        condition=offer.get("itemCondition"),
                                    ),
                                    html,
                                )
                            )

                    if result:
                        return [offer for offer in result if offer.deeplink]
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue

            return []
        except Exception:
            return []

    def _normalize_offer(self, offer: HotlineOfferSourceModel, html: str) -> HotlineOfferSourceModel:
        offer.deeplink = self._to_absolute_hotline_url(offer.deeplink)

        if offer.original_url:
            offer.original_url = self._to_external_url(offer.original_url)

        if not offer.title:
            offer.title = self._extract_product_title(html)

        if not offer.condition:
            offer.condition = "new"

        return offer

    def _extract_product_title(self, html: str) -> str | None:
        for pattern in [
            r'metaData:\{title:"([^"]+)"',
            r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"',
            r"<title>(.*?)</title>",
        ]:
            m = re.search(pattern, html, flags=re.DOTALL | re.IGNORECASE)
            if m:
                title = self._clean_text_value(m.group(1))
                if title:
                    return title
        return None

    def _to_absolute_hotline_url(self, value: str | None) -> str | None:
        if not value:
            return None
        normalized = self._decode_js_url(value)
        if normalized.startswith("http://") or normalized.startswith("https://"):
            return normalized
        if normalized.startswith("//"):
            return f"https:{normalized}"
        if normalized.startswith("/"):
            return urljoin(self._BASE_URL, normalized)
        return normalized

    def _to_external_url(self, value: object) -> str | None:
        if value is None:
            return None

        raw = self._decode_js_url(str(value)).strip()
        if not raw:
            return None

        if raw.startswith("/"):
            return None

        if raw.startswith("//"):
            raw = f"https:{raw}"
        elif not raw.startswith("http://") and not raw.startswith("https://"):
            if re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/.*)?", raw):
                raw = f"https://{raw}"
            else:
                return None

        parsed = urlsplit(raw)
        if not parsed.netloc:
            return None

        scheme = parsed.scheme or "https"
        path = parsed.path or ""
        query = f"?{parsed.query}" if parsed.query else ""
        fragment = f"#{parsed.fragment}" if parsed.fragment else ""
        return f"{scheme}://{parsed.netloc}{path}{query}{fragment}"

    def _extract_nuxt_alias_map(self, html: str) -> dict[str, object]:
        m = re.search(r"window\.__NUXT__=\(function\((.*?)\)\{.*?\}\((.*)\)\);", html, flags=re.DOTALL)
        if not m:
            return {}

        params = [part.strip() for part in m.group(1).split(",") if part.strip()]
        raw_args = self._split_top_level_csv(m.group(2))

        aliases: dict[str, object] = {}
        for idx, key in enumerate(params):
            if idx >= len(raw_args):
                break
            aliases[key] = self._parse_js_arg_token(raw_args[idx])
        return aliases

    @staticmethod
    def _split_top_level_csv(raw: str) -> list[str]:
        parts: list[str] = []
        buf: list[str] = []
        depth_round = 0
        depth_square = 0
        depth_curly = 0
        in_quote = False
        escape = False

        for ch in raw:
            if in_quote:
                buf.append(ch)
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_quote = False
                continue

            if ch == '"':
                in_quote = True
                buf.append(ch)
                continue

            if ch == "(":
                depth_round += 1
            elif ch == ")":
                depth_round = max(0, depth_round - 1)
            elif ch == "[":
                depth_square += 1
            elif ch == "]":
                depth_square = max(0, depth_square - 1)
            elif ch == "{":
                depth_curly += 1
            elif ch == "}":
                depth_curly = max(0, depth_curly - 1)

            if ch == "," and depth_round == 0 and depth_square == 0 and depth_curly == 0:
                part = "".join(buf).strip()
                if part:
                    parts.append(part)
                buf = []
                continue

            buf.append(ch)

        tail = "".join(buf).strip()
        if tail:
            parts.append(tail)
        return parts

    def _parse_js_arg_token(self, token: str) -> object:
        value = token.strip()
        if not value:
            return None
        if value == "null":
            return None
        if value == "true":
            return True
        if value == "false":
            return False
        if re.fullmatch(r"-?\d+", value):
            return int(value)
        if re.fullmatch(r"-?\d+\.\d+", value):
            return float(value)
        if value.startswith('"') and value.endswith('"') and len(value) >= 2:
            return self._decode_js_url(value[1:-1])
        return value

    def _resolve_nuxt_value(self, node_data: str, key: str, aliases: dict[str, object]) -> object:
        m = re.search(rf"{re.escape(key)}:(\"(?:\\.|[^\"])*\"|[^,}}]+)", node_data)
        if not m:
            return None

        token = m.group(1).strip()
        if token.startswith('"') and token.endswith('"'):
            return self._decode_js_url(token[1:-1])
        if token in aliases:
            return aliases[token]
        return self._parse_js_arg_token(token)

    @staticmethod
    def _decode_js_url(value: str) -> str:
        return value.replace(r"\u002F", "/").replace(r"\/", "/")

    @staticmethod
    def _clean_text_value(value: str | None) -> str | None:
        if not value:
            return None
        cleaned = re.sub(r"\s+", " ", value).strip()
        return cleaned or None
