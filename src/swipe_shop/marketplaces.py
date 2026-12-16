from __future__ import annotations

import os
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlparse

import httpx
from dotenv import load_dotenv

from .models import Offer
from .errors import MarketplaceNotConfigured, ScrapeError

load_dotenv()

_EBAY_MARKETPLACES = {
    "www.ebay.pl": "EBAY_PL",
    "ebay.pl": "EBAY_PL",
}
_EBAY_TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
_EBAY_SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"


class EbayScraper:
    """Search eBay's official Browse API using an application access token."""

    def __init__(self, timeout: float = 25.0) -> None:
        self.timeout = timeout

    @staticmethod
    def supports_url(url: str) -> bool:
        parsed = urlparse(url)
        return parsed.scheme == "https" and (parsed.hostname or "").lower() in _EBAY_MARKETPLACES

    def iter_pages(
        self,
        query: str = "",
        *,
        search_url: str | None = None,
        limit: int | None = 100,
    ) -> Iterator[list[Offer]]:
        if limit is not None and not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        query, marketplace = self._query_and_marketplace(query, search_url)
        if not query:
            raise ValueError("Provide search text or an eBay search URL")

        client_id = os.getenv("EBAY_CLIENT_ID")
        client_secret = os.getenv("EBAY_CLIENT_SECRET")
        if not client_id or not client_secret:
            raise MarketplaceNotConfigured("eBay skipped because EBAY_CLIENT_ID or EBAY_CLIENT_SECRET is not set")

        seen: set[str] = set()
        yielded = 0
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
                token_response = client.post(
                    _EBAY_TOKEN_URL,
                    data={"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"},
                    auth=(client_id, client_secret),
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                token_response.raise_for_status()
                token = token_response.json()["access_token"]
                offset = 0
                while limit is None or yielded < limit:
                    page_size = min(200, limit - yielded) if limit is not None else 200
                    response = client.get(
                        _EBAY_SEARCH_URL,
                        params={"q": query, "limit": page_size, "offset": offset},
                        headers={
                            "Authorization": f"Bearer {token}",
                            "X-EBAY-C-MARKETPLACE-ID": marketplace,
                            "Accept-Language": "pl-PL",
                            "Accept": "application/json",
                        },
                    )
                    response.raise_for_status()
                    payload = response.json()
                    summaries = payload.get("itemSummaries", [])
                    page_offers = [offer for item in summaries if (offer := self._normalize(item)) is not None]
                    new_offers = [offer for offer in page_offers if offer.id not in seen]
                    if not new_offers:
                        break
                    if limit is not None:
                        new_offers = new_offers[:limit - yielded]
                    seen.update(offer.id for offer in new_offers)
                    yielded += len(new_offers)
                    yield new_offers
                    offset += len(summaries)
                    if not summaries or len(summaries) < page_size:
                        break
        except httpx.HTTPError as exc:
            raise ScrapeError(f"eBay Browse API request failed: {exc}") from exc
        except (KeyError, ValueError) as exc:
            raise ScrapeError(f"eBay Browse API returned an unexpected response: {exc}") from exc

    @staticmethod
    def _query_and_marketplace(query: str, search_url: str | None) -> tuple[str, str]:
        marketplace = os.getenv("EBAY_MARKETPLACE_ID", "EBAY_PL").upper()
        if search_url:
            parsed = urlparse(search_url)
            host_marketplace = _EBAY_MARKETPLACES.get((parsed.hostname or "").lower())
            if parsed.scheme != "https" or host_marketplace is None:
                raise ValueError("eBay URL must be an https search URL on a supported ebay.* marketplace")
            marketplace = host_marketplace
            params = parse_qs(parsed.query)
            query = next((params[key][0] for key in ("_nkw", "q", "keywords") if params.get(key)), query)
        if marketplace != "EBAY_PL":
            raise ValueError("This SwipeShop build uses Polish pricing; set EBAY_MARKETPLACE_ID=EBAY_PL")
        return query.strip(), marketplace

    @staticmethod
    def _normalize(item: dict) -> Offer | None:
        try:
            item_id = str(item["itemId"])
            title = str(item["title"]).strip()
            price = Decimal(str(item["price"]["value"]))
            currency = str(item["price"]["currency"])
            image_url = item.get("image", {}).get("imageUrl")
            if not image_url:
                image_url = next((image.get("imageUrl") for image in item.get("thumbnailImages", []) if image.get("imageUrl")), None)
            if not item_id or not title or price <= 0 or not currency or not image_url:
                return None

            attributes: dict[str, str] = {}
            brand = None
            for aspect in item.get("localizedAspects", []):
                name = str(aspect.get("name", "")).strip()
                values = aspect.get("value") or aspect.get("values") or []
                value = str(values[0] if isinstance(values, list) and values else values).strip()
                if name and value:
                    if name.lower() == "brand":
                        brand = value
                    elif name.lower() in {"condition", "size", "color", "department"}:
                        attributes[name.lower()] = value
            if item.get("condition"):
                attributes.setdefault("condition", str(item["condition"]))
            categories = item.get("categories") or []
            category = categories[0].get("categoryName") if categories else None
            return Offer(
                id=f"ebay:{item_id}",
                source="ebay",
                title=title,
                description=item.get("shortDescription"),
                brand=brand,
                category=category,
                attributes=attributes,
                price_amount=price,
                currency=currency,
                image_urls=[image_url],
                offer_url=item["itemWebUrl"],
                availability="unknown",
            )
        except (KeyError, TypeError, InvalidOperation, ValueError):
            return None
