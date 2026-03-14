class ParserError(Exception):
    """Base error for parser application."""


class SourceNotSupportedError(ParserError):
    """URL host is not supported by any source adapter."""


class UpstreamTimeoutError(ParserError):
    """Timeout while fetching upstream source data."""


class UpstreamHTTPError(ParserError):
    """HTTP error from upstream source."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(message)


class ParseDataError(ParserError):
    """Response payload is malformed or cannot be parsed."""


class DataStoreError(ParserError):
    """Data store operation failed."""
