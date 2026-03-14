from datetime import datetime, timezone

from pymongo.errors import PyMongoError

from app.core.exceptions import DataStoreError


class ProductRepository:
    def __init__(self, db):
        self._offers = db["offers"]
        self._comments = db["comments"]

    async def save_offers(self, url: str, offers: list[dict]) -> None:
        try:
            await self._offers.update_one(
                {"url": url},
                {
                    "$set": {
                        "url": url,
                        "offers": offers,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
                upsert=True,
            )
        except PyMongoError as exc:
            raise DataStoreError(str(exc)) from exc

    async def save_comments(self, url: str, comments: list[dict]) -> None:
        try:
            await self._comments.update_one(
                {"url": url},
                {
                    "$set": {
                        "url": url,
                        "comments": comments,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
                upsert=True,
            )
        except PyMongoError as exc:
            raise DataStoreError(str(exc)) from exc
