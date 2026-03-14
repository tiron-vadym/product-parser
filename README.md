# Product Parser

Async service for parsing product offers and reviews with MongoDB persistence.

## Tech Stack

- Python 3.11+
- FastAPI (async)
- Pydantic v2
- httpx (async HTTP)
- BeautifulSoup + lxml
- Playwright (fallback for dynamic content)
- MongoDB + motor (async)
- Docker + docker-compose

## Features

- `GET /product/offers` for offers from Hotline
- `GET /product/comments` for reviews from Comfy and Brain
- Automatic review source detection by URL
- URL normalization (removes language prefix and trailing slash)
- Result persistence to MongoDB
- Upstream timeout/parsing/validation error handling
- Optional API key authorization via `X-API-Key`

## Project Structure

- `app/main.py` - application initialization and lifecycle
- `app/api/routes/product.py` - REST endpoints
- `app/services/product_service.py` - business logic and mapping source -> internal -> API
- `app/clients/*.py` - source clients (Hotline/Comfy/Brain)
- `app/models/source.py` - source models
- `app/models/internal.py` - internal models
- `app/models/api.py` - API models
- `app/repositories/product_repository.py` - async Mongo repository

## Quick Start (Docker)

1. Copy the environment variables template:

```powershell
Copy-Item .env.example .env
```

2. (Optional) Fill `COMFY_SKU_MAP_JSON` in `.env` if Comfy SKU fallback is needed.

3. Start services:

```bash
docker compose up --build
```

API will be available at `http://localhost:8000`.

Health check:

```bash
curl -X GET "http://localhost:8000/health"
```

## Local Run Without Docker

1. Create a virtual environment and install dependencies:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
```

2. Start MongoDB locally (for example, in Docker):

```bash
docker run --name product-parser-mongo -p 27017:27017 -d mongo:7
```

3. Start API:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## API

### 1) Hotline Offers

`GET /product/offers?url=...&timeout_limit=5&count_limit=10&price_sort=asc`

Parameters:
- `url` (required)
- `timeout_limit` (optional, seconds)
- `count_limit` (optional)
- `price_sort` (optional: `asc`/`desc`)
- `sort` (optional alias for `price_sort`)

Example:

```bash
curl -X GET "http://localhost:8000/product/offers?url=https://hotline.ua/bt-vyazalnye-mashiny/silver-reed-sk840srp60n&timeout_limit=5&count_limit=10&price_sort=asc"
```

### 2) Comfy/Brain Reviews

`GET /product/comments?url=...&date_to=2024-02-08&comfy_sku=...`

Parameters:
- `url` (required)
- `date_to` (optional, `YYYY-MM-DD`)
- `comfy_sku` (optional, for Comfy fallback via `api/reviews/v2/sc`)

Examples:

```bash
curl -X GET "http://localhost:8000/product/comments?url=https://comfy.ua/ua/product/...&date_to=2024-02-08"
curl -X GET "http://localhost:8000/product/comments?url=https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html&comfy_sku=3579740"
curl -X GET "http://localhost:8000/product/comments?url=https://brain.com.ua/product/..."
```

### Comfy SKU Map (optional)

If Comfy returns an anti-bot page (or an empty review list), you need to provide SKU:
- one-time in request via `comfy_sku=...`, or
- via `COMFY_SKU_MAP_JSON` env variable (convenient to keep in `.env`, see `.env.example`).

PowerShell example:

```powershell
$env:COMFY_SKU_MAP_JSON='{"https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html":"3579740"}'
```

Docker Compose (`.env` file) example:

```dotenv
COMFY_SKU_MAP_JSON={"https://comfy.ua/smartfon-apple-iphone-17-pro-max-256gb-cosmic-orange.html":"3579740"}
```

URLs in this map are normalized in the same way as the input endpoint `url`.

## Errors

- `408` - upstream timeout
- `429` - upstream rate limit
- `502` - upstream/parsing error
- `503` - Mongo/storage error
- `422` - request validation errors

## Tests

```bash
pytest -q
```

## Source Notes

The service uses an API-first strategy (tries source API first), then falls back to HTML and Playwright for JS-rendered content.
Because source markup/hidden APIs may change, selectors and API endpoints may require periodic updates.
