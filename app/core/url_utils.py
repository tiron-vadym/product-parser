from urllib.parse import urlsplit, urlunsplit

from pydantic import HttpUrl


class UrlNormalizer:
    _lang_segments = {"ua", "ru", "uk", "en"}

    @classmethod
    def normalize(cls, raw_url: str | HttpUrl) -> str:
        parsed = urlsplit(str(raw_url).strip())
        netloc = parsed.netloc.lower()

        parts = [part for part in parsed.path.split("/") if part]
        if parts and parts[0].lower() in cls._lang_segments:
            parts = parts[1:]

        clean_path = "/" + "/".join(parts) if parts else ""
        return urlunsplit((parsed.scheme.lower(), netloc, clean_path, "", ""))
