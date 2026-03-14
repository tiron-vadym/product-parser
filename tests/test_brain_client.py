import httpx

from app.clients.brain import BrainClient


def test_parse_comments_from_html_handles_non_strict_json_ld() -> None:
    client = BrainClient(http_client=httpx.AsyncClient())

    html = '''
    <html>
      <head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org/",
          "@type": "Product",
          "review": [
            {
              "reviewRating": {"ratingValue": 5},
              "reviewBody": "Line1
Line2",
              "datePublished": "2026-03-01"
            }
          ]
        }
        </script>
      </head>
      <body></body>
    </html>
    '''

    comments = client._parse_comments_from_html(html)

    assert len(comments) == 1
    assert comments[0].rating == 5
    assert "Line1" in (comments[0].comment_html or "")
    assert str(comments[0].created_at).startswith("2026-03-01")


def test_parse_comments_from_brain_blocks_dedupes_by_cid() -> None:
    client = BrainClient(http_client=httpx.AsyncClient())

    html = '''
    <html>
      <head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org/",
          "@type": "Product",
          "review": [
            {
              "reviewRating": {"ratingValue": 5},
              "reviewBody": "Great UPS",
              "datePublished": "2026-03-08"
            }
          ]
        }
        </script>
      </head>
      <body>
        <div class="br-pt-bc-item deep-1" data-cid="111">
          <div class="br-pt-bc-date">08 березня 2026</div>
          <div class="br-pt-bc-rating" data-comment-mark="5"></div>
          <div class="br-comment-text"><p>Great UPS</p></div>
        </div>
        <div class="br-pt-bc-item deep-2" data-cid="112">
          <div class="br-pt-bc-date">09 березня 2026</div>
          <div class="br-comment-text"><p>Store reply</p></div>
        </div>
        <div class="br-pt-bc-item deep-1" data-cid="111">
          <div class="br-pt-bc-date">08 березня 2026</div>
          <div class="br-pt-bc-rating" data-comment-mark="5"></div>
          <div class="br-comment-text"><p>Great UPS</p></div>
        </div>
      </body>
    </html>
    '''

    comments = client._parse_comments_from_html(html)

    assert len(comments) == 1
    assert (comments[0].comment_html or "") == "Great UPS"
    assert str(comments[0].created_at).startswith("2026-03-08")


def test_parse_api_payload_dedup_prefers_entry_with_date() -> None:
    client = BrainClient(http_client=httpx.AsyncClient())

    payload = {
        "reviews": [
            {
                "rating": 5,
                "comment": "Same review text",
                "created_at": None,
            },
            {
                "rating": 5,
                "comment": "Same review text",
                "created_at": "2026-02-14T00:00:00Z",
            },
        ]
    }

    parsed = client._parse_api_payload(payload)
    deduped = client._dedupe_comments(parsed)

    assert len(deduped) == 1
    assert (deduped[0].comment_html or "") == "Same review text"
    assert str(deduped[0].created_at).startswith("2026-02-14")


def test_dedupe_comments_handles_unicode_and_entities_variants() -> None:
    client = BrainClient(http_client=httpx.AsyncClient())

    payload = {
        "reviews": [
            {
                "rating": 5,
                "comment": "Під&#39;єднання коннект 5в та роутер12в\u200b, Коннектикут діод горить алеінтернет на вайфай роутер не передає.",
                "created_at": None,
            },
            {
                "rating": 5,
                "comment": "Під'єднання коннект 5в та роутер12в, Коннектикут діод горить алеінтернет на вайфай роутер не передає.",
                "created_at": "2026-02-14T00:00:00Z",
            },
        ]
    }

    parsed = client._parse_api_payload(payload)
    deduped = client._dedupe_comments(parsed)

    assert len(deduped) == 1
    assert str(deduped[0].created_at).startswith("2026-02-14")
