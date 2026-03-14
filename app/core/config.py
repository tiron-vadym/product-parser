from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "product-parser"
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    mongo_dsn: str = "mongodb://mongo:27017"
    mongo_db: str = "product_parser"

    request_timeout: float = 15.0
    api_key: str | None = Field(default=None, description="Optional API key auth")
    comfy_sku_map_json: str | None = Field(
        default=None,
        description="Optional JSON object map: normalized_comfy_url -> sku",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
