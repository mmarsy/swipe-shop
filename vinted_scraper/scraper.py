from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from collections.abc import Iterator
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

from .models import Offer

BASE_URL = "https://www.vinted.pl"
_PRICE_RE = re.compile(r"(?P<amount>\d[\d\s.,]*)\s*(?:zł|PLN)", re.IGNORECASE)
_ITEM_PATH_RE = re.compile(r"^/items/(\d+)(?:-|$)")


class ScrapeError(RuntimeError):
    """Raised when Vinted cannot be fetched or its page has no usable cards."""


class VintedScraper:
    """Fetch successive public Vinted Poland catalogue pages and normalize cards.

    Requests are bounded by the requested offer limit. The scraper does not log
    in, follow private APIs, or try to bypass access controls. Use a modest rate.
    """

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    @staticmethod
    def search_url(query: str, category_url: str | None = None) -> str:
        if category_url:
            parsed = urlparse(category_url)
            if parsed.scheme != "https" or parsed.hostname != "www.vinted.pl" or not parsed.path.startswith("/catalog"):
                raise ValueError("Category URL must be a public https://www.vinted.pl/catalog page")
            return category_url
        return f"{BASE_URL}/catalog?search_text={quote_plus(query.strip())}"

    def scrape(self, query: str = "", *, category_url: str | None = None, limit: int = 100) -> list[Offer]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        offers: list[Offer] = []
        for page_offers in self.iter_pages(query, category_url=category_url, limit=limit):
            offers.extend(page_offers)
        return offers

    def iter_pages(
        self,
        query: str = "",
        *,
        category_url: str | None = None,
        limit: int | None = None,
    ) -> Iterator[list[Offer]]:
        """Yield unique offers a catalogue page at a time; ``None`` has no offer cap."""
        if limit is not None and not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        if not category_url and not query.strip():
            raise ValueError("Provide a search query or a Vinted catalog URL")

        url = self.search_url(query, category_url)
        parsed_url = urlparse(url)
        query_params = parse_qsl(parsed_url.query, keep_blank_values=True)
        try:
            start_page = max(1, int(next((value for key, value in query_params if key == "page"), "1")))
        except ValueError:
            start_page = 1
        query_params = [(key, value) for key, value in query_params if key != "page"]

        seen_ids: set[str] = set()
        yielded = 0
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=True,
                headers={
                    "User-Agent": "pr-alg-catalog/0.1 (public catalogue reader)",
                    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.7",
                },
            ) as client:
                page = start_page
                while limit is None or yielded < limit:
                    page_url = urlunparse(parsed_url._replace(query=urlencode([*query_params, ("page", str(page))])))
                    response = client.get(page_url)
                    response.raise_for_status()
                    if urlparse(str(response.url)).hostname != "www.vinted.pl":
                        raise ScrapeError("Vinted redirected away from www.vinted.pl; refusing to parse the response")

                    try:
                        page_offers = self.parse_catalog(response.text, str(response.url))
                    except ScrapeError:
                        if not yielded:
                            raise
                        break
                    new_offers = [offer for offer in page_offers if offer.id not in seen_ids]
                    if not new_offers:
                        break
                    if limit is not None:
                        new_offers = new_offers[:limit - yielded]
                    seen_ids.update(offer.id for offer in new_offers)
                    yielded += len(new_offers)
                    yield new_offers
                    page += 1
        except httpx.HTTPError as exc:
            raise ScrapeError(f"Vinted request failed: {exc}") from exc

    @classmethod
    def parse_catalog(cls, html: str, page_url: str = BASE_URL) -> list[Offer]:
        soup = BeautifulSoup(html, "html.parser")
        offers: list[Offer] = []
        seen: set[str] = set()
        observed_at = datetime.now(timezone.utc)
        page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
        page_category = re.sub(r"\s*\|\s*Vinted\s*$", "", page_title, flags=re.IGNORECASE).strip()
        if page_category.lower() in {"", "vinted", "przedmioty", "items"}:
            page_category = None

        # Current Vinted cards place the listing link over an image container;
        # the image is its sibling, not a child of the anchor itself.
        for anchor in soup.select('a[data-testid^="product-item-id-"][href*="/items/"]'):
            href = anchor.get("href", "")
            match = _ITEM_PATH_RE.match(href)
            if not match:
                continue
            item_id = match.group(1)
            if item_id in seen:
                continue

            card = anchor.parent.parent if anchor.parent and anchor.parent.parent else anchor.parent
            image = card.select_one("img") if card else None
            if image is None:
                continue
            alt = str(image.get("alt") or "").strip()
            text = " ".join(card.stripped_strings) if card else " ".join(anchor.stripped_strings)
            image_url = image.get("src") or image.get("data-src")
            if not image_url:
                srcset = image.get("srcset", "")
                image_url = srcset.split(",")[-1].strip().split(" ")[0] if srcset else None
            if not image_url:
                continue

            # Vinted supplies card metadata in image alt text and visible card copy.
            title = re.split(r",\s*(?:marka|brand)\s*:", alt, maxsplit=1, flags=re.IGNORECASE)[0].strip()
            title = re.sub(r"^Image:\s*", "", title, flags=re.IGNORECASE)
            if not title:
                title = next((part.strip() for part in anchor.stripped_strings if part.strip()), "")
            if not title:
                continue

            prices = cls._prices(text + " " + alt)
            if not prices:
                continue
            price, total = prices[0], prices[1] if len(prices) > 1 else None
            attrs: dict[str, str] = {}
            brand = cls._metadata(alt, ("marka", "brand"))
            condition = cls._metadata(alt, ("stan", "condition"))
            size = cls._metadata(alt, ("rozmiar", "size"))
            if condition:
                attrs["condition"] = condition
            if size:
                attrs["size"] = size

            try:
                offer = Offer(
                    id=f"vinted:{item_id}",
                    title=title,
                    brand=brand,
                    category=page_category,
                    attributes=attrs,
                    price_amount=price,
                    currency="PLN",
                    buyer_total_amount=total,
                    image_urls=[urljoin(page_url, image_url)],
                    offer_url=urljoin(BASE_URL, href),
                    # Public cards do not provide authoritative inventory state.
                    availability="unknown",
                    observed_at=observed_at,
                )
            except Exception:
                continue
            seen.add(item_id)
            offers.append(offer)

        if not offers:
            raise ScrapeError("No offer cards found. Vinted may have changed its public page or returned a challenge page.")
        return offers

    @staticmethod
    def _metadata(text: str, labels: tuple[str, ...]) -> str | None:
        for label in labels:
            match = re.search(rf"{re.escape(label)}\s*:\s*([^,]+)", text, re.IGNORECASE)
            if match:
                value = match.group(1).strip()
                return value if value and value.lower() not in {"brak", "no brand"} else None
        return None

    @staticmethod
    def _prices(text: str) -> list[Decimal]:
        values: list[Decimal] = []
        for match in _PRICE_RE.finditer(text):
            raw = match.group("amount").replace("\u00a0", "").replace(" ", "")
            if "," in raw and "." in raw:
                raw = raw.replace(".", "").replace(",", ".")
            elif "," in raw:
                raw = raw.replace(",", ".")
            elif raw.count(".") > 1:
                raw = raw.replace(".", "")
            try:
                value = Decimal(raw)
            except InvalidOperation:
                continue
            if value > 0 and value not in values:
                values.append(value)
        return values

