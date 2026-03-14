import json
from abc import ABC

import httpx
from bs4 import BeautifulSoup

from app.core.exceptions import ParseDataError, UpstreamHTTPError, UpstreamTimeoutError


class BaseSourceClient(ABC):
    def __init__(self, http_client: httpx.AsyncClient):
        self.http_client = http_client

    async def _fetch_text(self, url: str) -> str:
        try:
            response = await self.http_client.get(url)
            response.raise_for_status()
            return response.text
        except httpx.TimeoutException as exc:
            raise UpstreamTimeoutError(str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            raise UpstreamHTTPError(exc.response.status_code, str(exc)) from exc

    async def _fetch_json(self, url: str) -> dict | list:
        try:
            response = await self.http_client.get(url)
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as exc:
            raise UpstreamTimeoutError(str(exc)) from exc
        except httpx.HTTPStatusError as exc:
            raise UpstreamHTTPError(exc.response.status_code, str(exc)) from exc
        except json.JSONDecodeError as exc:
            raise ParseDataError(str(exc)) from exc

    @staticmethod
    def _strip_html(value: str | None) -> str:
        if not value:
            return ""
        soup = BeautifulSoup(value, "lxml")
        return " ".join(soup.get_text(" ", strip=True).split())
