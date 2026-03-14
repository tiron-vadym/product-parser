from fastapi import Header, HTTPException, Request

from app.core.config import get_settings


def get_offer_service(request: Request):
    return request.app.state.offer_service


def get_comment_service(request: Request):
    return request.app.state.comment_service


async def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    settings = get_settings()

    if not settings.api_key:
        return None

    if not x_api_key:
        raise HTTPException(status_code=401, detail="API key required")
    if x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return None
