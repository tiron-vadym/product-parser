from app.core.url_utils import UrlNormalizer


def test_normalize_removes_lang_and_trailing_slash() -> None:
    raw = "https://Comfy.ua/ua/product/abc123/?ref=1#top"
    assert UrlNormalizer.normalize(raw) == "https://comfy.ua/product/abc123"


def test_normalize_keeps_product_path_without_lang() -> None:
    raw = "https://hotline.ua/bt-vyazalnye-mashiny/silver-reed-sk840srp60n/"
    assert UrlNormalizer.normalize(raw) == "https://hotline.ua/bt-vyazalnye-mashiny/silver-reed-sk840srp60n"
