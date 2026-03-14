from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api.errors import register_exception_handlers
from app.api.routes.product import router as product_router
from app.clients.brain import BrainClient
from app.clients.comfy import ComfyClient
from app.clients.hotline import HotlineClient
from app.core.config import get_settings
from app.db.mongo import MongoManager
from app.repositories.product_repository import ProductRepository
from app.services.product_service import CommentService, OfferService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    mongo = MongoManager(settings)
    await mongo.connect()

    http_client = httpx.AsyncClient(timeout=settings.request_timeout, follow_redirects=True)
    repository = ProductRepository(mongo.db)

    hotline_client = HotlineClient(http_client)
    comfy_client = ComfyClient(http_client)
    brain_client = BrainClient(http_client)

    app.state.offer_service = OfferService(hotline_client=hotline_client, repository=repository)
    app.state.comment_service = CommentService(
        comfy_client=comfy_client,
        brain_client=brain_client,
        repository=repository,
    )

    app.state.http_client = http_client
    app.state.mongo = mongo

    yield

    await http_client.aclose()
    await mongo.close()


settings = get_settings()
app = FastAPI(title=settings.app_name, lifespan=lifespan)
register_exception_handlers(app)
app.include_router(product_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
