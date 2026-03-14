from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import (
    DataStoreError,
    ParseDataError,
    SourceNotSupportedError,
    UpstreamHTTPError,
    UpstreamTimeoutError,
)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(UpstreamTimeoutError)
    async def timeout_handler(_: Request, exc: UpstreamTimeoutError) -> JSONResponse:
        return JSONResponse(status_code=408, content={"detail": str(exc)})

    @app.exception_handler(UpstreamHTTPError)
    async def upstream_http_handler(_: Request, exc: UpstreamHTTPError) -> JSONResponse:
        if exc.status_code == 429:
            status_code = 429
        elif 500 <= exc.status_code < 600:
            status_code = 502
        elif exc.status_code == 408:
            status_code = 408
        else:
            status_code = 502
        return JSONResponse(status_code=status_code, content={"detail": str(exc)})

    @app.exception_handler(ParseDataError)
    async def parse_handler(_: Request, exc: ParseDataError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.exception_handler(SourceNotSupportedError)
    async def source_handler(_: Request, exc: SourceNotSupportedError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(DataStoreError)
    async def datastore_handler(_: Request, exc: DataStoreError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": exc.errors()})
