from html.parser import HTMLParser
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from fastapi import APIRouter, HTTPException, Query
from rapidfuzz.fuzz import token_sort_ratio
from db import get_connection

router = APIRouter(prefix="/api/products")

# Loaded once at startup by main.py — list of (id, name) tuples
canonical_cache: list = []
image_cache: dict[str, str | None] = {}


class OpenGraphImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.image_url: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        if self.image_url or tag.lower() != "meta":
            return

        attr_map = {key.lower(): value for key, value in attrs if value}
        property_name = attr_map.get("property", "").lower()
        name = attr_map.get("name", "").lower()

        if property_name in {"og:image", "og:image:url"} or name in {"og:image", "twitter:image"}:
            self.image_url = attr_map.get("content")


def get_og_image(product_url: str | None) -> str | None:
    if not product_url:
        return None

    if product_url in image_cache:
        return image_cache[product_url]

    try:
        request = Request(
            product_url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/121.0 Safari/537.36"
                )
            },
        )
        with urlopen(request, timeout=5) as response:
            content_type = response.headers.get("content-type", "")
            if "text/html" not in content_type:
                image_cache[product_url] = None
                return None

            html = response.read(250_000).decode("utf-8", errors="ignore")

        parser = OpenGraphImageParser()
        parser.feed(html)
        image_url = urljoin(product_url, parser.image_url) if parser.image_url else None
    except Exception:
        image_url = None

    image_cache[product_url] = image_url
    return image_url


def listing_price(listing: dict) -> float:
    price = listing["online_price"] if listing["online_price"] is not None else listing["regular_price"]
    return float(price) if price is not None else float("inf")


@router.get("/search")
def search(q: str = Query(..., min_length=2), limit: int = Query(5, ge=1, le=20)):
    normalized_query = q.casefold()
    scored = [
        {
            "id": id,
            "name": name,
            "score": round(token_sort_ratio(normalized_query, name.casefold()) / 100, 2),
        }
        for id, name in canonical_cache
    ]
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:limit]


@router.get("/{canonical_id}/compare")
def compare(canonical_id: int):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT id, name FROM canonical_product WHERE id = %s", (canonical_id,))
    canonical = cur.fetchone()
    if not canonical:
        raise HTTPException(status_code=404, detail="Product not found")

    cur.execute("""
        SELECT
            s.name        AS store,
            p.name        AS product_name,
            p.regular_price,
            p.online_price,
            p.discount_pct,
            p.currency,
            p.url
        FROM product p
        JOIN store s ON s.id = p.store_id
        WHERE p.canonical_id = %s
          AND p.match_status = 'auto_matched'
        ORDER BY p.online_price ASC
    """, (canonical_id,))

    listings = [
        {
            "store":         row[0],
            "product_name":  row[1],
            "regular_price": row[2],
            "online_price":  row[3],
            "discount_pct":  row[4],
            "currency":      row[5],
            "url":           row[6],
        }
        for row in cur.fetchall()
    ]
    cheapest_listing = min(listings, key=listing_price, default=None)
    image_url = get_og_image(cheapest_listing["url"] if cheapest_listing else None)

    cur.close()
    conn.close()

    return {
        "canonical_id": canonical[0],
        "name":         canonical[1],
        "image_url":    image_url,
        "listings":     listings,
    }
